from contextlib import contextmanager
from core import plugin_updates
from core.fs.local import LocalFileSystem
from core.plugin_catalog import CatalogPlugin
from core.github import GitHubRepo
from core.plugin_list import PluginListEntry, PluginOs, PluginSource
from fman import YES
from fman.fs import FileSystem
from fman.impl.plugins.mother_fs import MotherFileSystem
from fman.url import as_os_path, splitscheme
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Barrier
import sys
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import URLError

import json
import io
import os
import shutil
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[8] / 'tools' / 'fman_ui'))


def entry(name='Example', source=PluginSource.GITHUB,
		location='https://github.com/owner/repo', version='v1'):
	return PluginListEntry(
		name, source, location, version, PluginOs.LINUX, '2.1.4'
	)


class LatestRefTest(TestCase):
	def test_uses_release(self):
		repo = Mock(spec=GitHubRepo)
		repo.get_latest_release.return_value = 'v2'
		self.assertEqual('v2', plugin_updates.latest_ref(repo))
		repo.get_latest_commit.assert_not_called()

	def test_no_release_does_not_fall_back_when_setting_is_off(self):
		repo = Mock(spec=GitHubRepo)
		repo.get_latest_release.side_effect = LookupError
		with patch.object(plugin_updates, 'is_enabled', return_value=False):
			with self.assertRaises(LookupError):
				plugin_updates.latest_ref(repo)
		repo.get_latest_commit.assert_not_called()

	def test_no_release_uses_commit_when_setting_is_on(self):
		repo = Mock(spec=GitHubRepo)
		repo.get_latest_release.side_effect = LookupError
		repo.get_latest_commit.return_value = 'a' * 40
		with patch.object(plugin_updates, 'is_enabled', return_value=True):
			self.assertEqual('a' * 40, plugin_updates.latest_ref(repo))

	def test_catalog_never_falls_back_to_commit(self):
		repo = Mock(spec=CatalogPlugin)
		repo.get_latest_release.side_effect = LookupError
		with patch.object(plugin_updates, 'is_enabled', return_value=True):
			with self.assertRaises(LookupError):
				plugin_updates.latest_ref(repo)


class RefDisplayTest(TestCase):
	def test_shortens_only_a_full_hex_sha(self):
		self.assertEqual('12345678', plugin_updates.display_ref('12345678' + 'a' * 32))
		self.assertEqual('1234567', plugin_updates.display_ref('1234567'))
		self.assertEqual('z' * 40, plugin_updates.display_ref('z' * 40))

	def test_installed_ref_reads_ref_then_version_and_tolerates_bad_file(self):
		with TemporaryDirectory() as directory:
			path = os.path.join(directory, 'Plugin.json')
			with open(path, 'w', encoding='utf-8') as file:
				json.dump({'version': 'v2'}, file)
			self.assertEqual('v2', plugin_updates.installed_ref(directory))
			with open(path, 'w', encoding='utf-8') as file:
				json.dump({'ref': 'v3', 'version': 'v2'}, file)
			self.assertEqual('v3', plugin_updates.installed_ref(directory))
			with open(path, 'w', encoding='utf-8') as file:
				file.write('{')
			self.assertEqual('', plugin_updates.installed_ref(directory))
		self.assertEqual('', plugin_updates.installed_ref('missing-plugin-dir'))


class RepoForInstalledTest(TestCase):
	def test_github_location_fetches_owner_and_repo(self):
		with patch.object(plugin_updates, 'fetch_repo') as fetch:
			result = plugin_updates.repo_for_installed(entry())
		fetch.assert_called_once_with('owner/repo')
		self.assertIs(result, fetch.return_value)

	def test_rejects_malformed_github_location(self):
		for location in ('https://github.com/owner', 'https://github.com/a/b/c',
				'https://github.com//repo', 'http://github.com/a/b'):
			with self.subTest(location=location), self.assertRaises(ValueError):
				plugin_updates.repo_for_installed(entry(location=location))

	def test_catalog_builds_catalog_repo(self):
		with patch.object(plugin_updates, 'FmanApiClient') as client, \
				patch.object(plugin_updates, 'CatalogPlugin') as catalog:
			result = plugin_updates.repo_for_installed(
				entry(source=PluginSource.CATALOG, location='CatalogName')
			)
		client.assert_called_once_with()
		catalog.assert_called_once_with(client.return_value, 'Example')
		self.assertIs(result, catalog.return_value)

	def test_gitlab_and_forgejo_use_repo_for_location(self):
		for source in (PluginSource.GITLAB, PluginSource.FORGEJO):
			with self.subTest(source=source), patch.object(
				plugin_updates, 'repo_for_location'
			) as fetch:
				repo = plugin_updates.repo_for_installed(entry(
					source=source, location='https://host/team/plugin'
				))
			fetch.assert_called_once_with(source, 'https://host/team/plugin')
			self.assertIs(repo, fetch.return_value)


class CheckInstalledTest(TestCase):
	def test_returns_each_version_state_and_keeps_going_after_failure(self):
		statuses = []
		for name, latest, error in (
			('changed', 'v2', None), ('current', 'v1', None),
			('unreleased', None, LookupError()), ('failed', None, URLError('offline')),
		):
			repo = Mock(spec=GitHubRepo)
			repo.get_latest_release.side_effect = error
			if error is None:
				repo.get_latest_release.return_value = latest
			statuses.append((name, repo))
		by_name = {name: repo for name, repo in statuses}
		with patch.object(
			plugin_updates, 'entry_for_installed',
			side_effect=lambda d: entry(name=d, version='v1')
		), patch.object(
			plugin_updates, 'repo_for_installed',
			side_effect=lambda e: by_name[e.name]
		), patch.object(plugin_updates, 'is_enabled', return_value=False):
			result = plugin_updates.check_installed([name for name, _ in statuses])
		self.assertEqual(
			[
				plugin_updates.VersionState.UPDATE_AVAILABLE,
				plugin_updates.VersionState.UP_TO_DATE,
				plugin_updates.VersionState.NO_RELEASE,
				plugin_updates.VersionState.CHECK_FAILED,
			], [status.state for status in result]
		)
		self.assertEqual('v2', result[0].latest)
		self.assertEqual(
			[name for name, _ in statuses], [status.name for status in result]
		)

	def test_newer_installed_version_is_not_offered_the_reviewed_one(self):
		# A release can be installed before its review, for example by an older fman.
		for installed, latest, expected in (
			('v1.2.0', 'v1.1.9', plugin_updates.VersionState.UP_TO_DATE),
			('1.9', 'v1.10', plugin_updates.VersionState.UPDATE_AVAILABLE),
			('a' * 40, 'v1.0', plugin_updates.VersionState.UPDATE_AVAILABLE),
		):
			repo = Mock(spec=GitHubRepo)
			repo.get_latest_release.return_value = latest
			with self.subTest(installed=installed), patch.object(
				plugin_updates, 'entry_for_installed',
				return_value=entry(version=installed)
			), patch.object(plugin_updates, 'repo_for_installed', return_value=repo):
				status, = plugin_updates.check_installed(['Example'])
				self.assertEqual(expected, status.state)

	def test_checks_plugins_concurrently(self):
		# Each check waits for the other: serial checks break the barrier.
		barrier = Barrier(2, timeout=5)
		def repo_for(e):
			barrier.wait()
			repo = Mock(spec=GitHubRepo)
			repo.get_latest_release.return_value = 'v1'
			return repo
		with patch.object(
			plugin_updates, 'entry_for_installed',
			side_effect=lambda d: entry(name=d, version='v1')
		), patch.object(plugin_updates, 'repo_for_installed', side_effect=repo_for):
			result = plugin_updates.check_installed(['a', 'b'])
		self.assertEqual(
			[plugin_updates.VersionState.UP_TO_DATE] * 2,
			[status.state for status in result]
		)

	def test_unreadable_metadata_and_missing_entry_are_unknown_source(self):
		# Keyed by dir, not call order: the checks run in parallel.
		def entry_for(plugin_dir):
			if plugin_dir == 'bad':
				raise OSError()
			return None
		with patch.object(
			plugin_updates, 'entry_for_installed', side_effect=entry_for
		):
			result = plugin_updates.check_installed(['bad', 'missing'])
		self.assertEqual(
			[plugin_updates.VersionState.UNKNOWN_SOURCE] * 2,
			[status.state for status in result]
		)


class PluginVersionStatusTest(TestCase):
	def test_hint_shows_both_versions_and_update_state(self):
		status = plugin_updates.PluginVersionStatus(
			'Example', '/plugin', '12345678' + 'a' * 32, '87654321' + 'b' * 32,
			plugin_updates.VersionState.UPDATE_AVAILABLE, Mock()
		)
		self.assertEqual(
			'installed 12345678 · latest 87654321 · update available', status.hint()
		)

	def test_hint_names_no_release_unknown_and_empty_installed(self):
		for state, expected in (
			(plugin_updates.VersionState.NO_RELEASE, 'none (no release)'),
			(plugin_updates.VersionState.CHECK_FAILED, 'unknown'),
			(plugin_updates.VersionState.UNKNOWN_SOURCE, 'unknown'),
		):
			with self.subTest(state=state):
				status = plugin_updates.PluginVersionStatus(
					'Example', '/plugin', '', '', state, None
				)
				self.assertEqual(
					'installed unknown · latest ' + expected, status.hint()
				)


class InProcessZipFileSystem(FileSystem):
	"""Reads archives without 7z.exe, which Core unit tests must not start."""

	scheme = 'zip://'

	def iterdir(self, path):
		with self._extracted(path) as entry:
			return os.listdir(entry)

	def is_dir(self, existing_path):
		with self._extracted(existing_path) as entry:
			return entry.is_dir()

	def copy(self, src_url, dst_url):
		with self._extracted(splitscheme(src_url)[1]) as entry:
			shutil.copytree(entry, as_os_path(dst_url))

	@contextmanager
	def _extracted(self, path):
		archive_path, member = path.split('.zip', 1)
		with TemporaryDirectory() as directory:
			with zipfile.ZipFile(archive_path + '.zip') as archive:
				archive.extractall(directory)
			yield Path(directory) / member.strip('/')


class ApplyUpdateTest(TestCase):
	def test_local_catalog_flow_updates_outdated_plugin_and_keeps_current_one(self):
		from plugin_update_fixtures import seed_plugin_update_fixtures
		with TemporaryDirectory() as root:
			profile = os.path.join(root, 'profile')
			os.makedirs(profile)
			manifest = seed_plugin_update_fixtures(Path(profile))
			settings = os.path.join(profile, 'Local', 'Settings.json')
			with open(settings, 'w', encoding='utf-8') as file:
				json.dump({'scripting_api': {
					'enabled': True, 'automation': True}}, file)
			thirdparty = os.path.join(profile, 'Plugins', 'Third-party')
			outdated = os.path.join(thirdparty, 'FmanOutdatedPluginFixture')
			current = os.path.join(thirdparty, 'FmanCurrentPluginFixture')
			environment = {
				'FMAN_DATA_DIRECTORY': profile,
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': str(manifest),
			}
			leftover = os.path.join(outdated, 'removed_in_v2.py')
			Path(leftover).touch()
			file_system = MotherFileSystem(None)
			for child in (LocalFileSystem(), InProcessZipFileSystem()):
				file_system.add_child(child.scheme, child)
			from core.commands import plugins as plugins_module
			selected_rows = []
			def choose_fixture(matcher, query=''):
				items = list(matcher(query))
				selected_rows.extend(items)
				item = next(item for item in items
					if item.title == 'FmanOutdatedPluginFixture')
				return 'FmanOutdatedPluginFixture', item.value
			with patch.dict(os.environ, environment, clear=True), \
				patch('core.plugin_list.FMAN_VERSION', '2.1.4'), \
				patch('core.plugin_installation._THIRDPARTY_PLUGINS_DIR',
					thirdparty), \
				patch('fman.fs._get_mother_fs', return_value=file_system), \
				patch('core.plugin_installation.unload_plugin'), patch.object(
					plugin_updates, 'load_installed_plugin', return_value=True), \
				patch.object(plugin_updates, 'record_install') as sync, \
				patch.object(plugin_updates, 'show_alert', side_effect=(YES, None)), \
				patch('core.commands.plugins.StatusMessage'), patch(
					'core.commands.plugins.show_quicksearch',
					side_effect=choose_fixture), patch(
					'core.commands.plugins.show_plugin_info',
					return_value=True) as show_info:
				plugins_module.InstallPlugin(None)()
			outdated_row = next(row for row in selected_rows
				if row.title == 'FmanOutdatedPluginFixture')
			current_row = next(row for row in selected_rows
				if row.title == 'FmanCurrentPluginFixture')
			self.assertIn(
				'installed v1.0.0 · latest v2.0.0 · update available',
				outdated_row.hint)
			self.assertIn(
				'installed v2.0.0 · latest v2.0.0', current_row.hint)
			self.assertEqual('A disposable plugin with a pending update.',
				outdated_row.description)
			self.assertEqual('A harmless local fixture for checking plugin updates.',
				show_info.call_args.args[1])
			with open(os.path.join(outdated, 'Plugin.json'),
					encoding='utf-8') as file:
				self.assertEqual({
					'source': 'catalog', 'location': 'FmanOutdatedPluginFixture',
					'ref': 'v2.0.0',
				}, json.load(file))
			self.assertEqual("VERSION = 'v2.0.0'\n", Path(
				outdated, 'fixture.py').read_text(encoding='utf-8'))
			self.assertFalse(os.path.exists(leftover))
			self.assertEqual('v2.0.0', plugin_updates.installed_ref(current))
			sync.assert_called_once()

	def test_catalog_installed_plugin_uses_latest_local_release_for_status(self):
		from core.plugin_catalog import CatalogPlugin
		client = Mock()
		client.get_catalog_releases.return_value = (
			Mock(version='v2.0.0'),
		)
		repo = CatalogPlugin(client, 'FmanOutdatedPluginFixture')
		installed = entry(
			name='FmanOutdatedPluginFixture',
		source=PluginSource.CATALOG,
			location='FmanOutdatedPluginFixture', version='v1.0.0')
		with patch.object(plugin_updates, 'entry_for_installed',
				return_value=installed), patch.object(
				plugin_updates, 'repo_for_installed', return_value=repo):
			status, = plugin_updates.check_installed(['/fixture/plugin'])
		self.assertEqual(plugin_updates.VersionState.UPDATE_AVAILABLE, status.state)
		self.assertEqual('v1.0.0', status.installed)
		self.assertEqual('v2.0.0', status.latest)
		self.assertIs(repo, status.repo)

	def test_download_failure_keeps_installed_plugin_and_never_removes_it(self):
		repo = Mock(spec=GitHubRepo)
		repo.download_zipball.side_effect = URLError('offline')
		status = plugin_updates.PluginVersionStatus(
			'Example', '/plugin', 'v1', 'v2',
			plugin_updates.VersionState.UPDATE_AVAILABLE, repo
		)
		with patch.object(plugin_updates, 'remove_plugin_dir') as remove:
			with self.assertRaises(URLError):
				plugin_updates.apply_update(status, Mock())
		remove.assert_not_called()

	def test_integration_check_hint_and_apply_update_replaces_plugin(self):
		with TemporaryDirectory() as root:
			plugin_dir = os.path.join(root, 'Example')
			os.mkdir(plugin_dir)
			plugin_json = os.path.join(plugin_dir, 'Plugin.json')
			with open(plugin_json, 'w', encoding='utf-8') as file:
				json.dump({'url': 'https://github.com/owner/repo', 'ref': 'v1'}, file)
			archive_buffer = io.BytesIO()
			with zipfile.ZipFile(archive_buffer, 'w') as archive:
				archive.writestr('Plugin.json', '{}')
			repo = Mock(spec=GitHubRepo)
			repo.get_latest_release.return_value = 'v2'
			repo.download_zipball.return_value = archive_buffer.getvalue()
			repo.url = 'https://api.github.com/repos/owner/repo'
			def remove_plugin(directory):
				shutil.rmtree(directory)
			def install_archive(name, contents):
				destination = os.path.join(root, name)
				os.mkdir(destination)
				with zipfile.ZipFile(io.BytesIO(contents)) as archive:
					archive.extractall(destination)
				return destination
			with (
				patch.object(plugin_updates, 'repo_for_installed', return_value=repo),
				patch.object(plugin_updates, 'is_enabled', return_value=False),
				patch('core.plugin_list.FMAN_VERSION', '2.1.4'),
				patch('core.plugin_installation._THIRDPARTY_PLUGINS_DIR', root),
				patch.object(
					plugin_updates, 'remove_plugin_dir', side_effect=remove_plugin
				),
				patch.object(
					plugin_updates, 'install_zip', side_effect=install_archive
				),
				patch.object(
					plugin_updates, 'load_installed_plugin', return_value=True
				),
				patch.object(plugin_updates, 'record_install') as sync,
			):
				status, = plugin_updates.check_installed([plugin_dir])
				self.assertEqual(
					'installed v1 · latest v2 · update available', status.hint()
				)
				self.assertTrue(plugin_updates.apply_update(status, Mock()))
			self.assertEqual('v2', plugin_updates.installed_ref(plugin_dir))
			sync.assert_called_once()

