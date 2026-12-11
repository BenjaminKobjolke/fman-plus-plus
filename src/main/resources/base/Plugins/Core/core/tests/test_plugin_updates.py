from core import plugin_updates
from core.plugin_catalog import CatalogPlugin
from core.github import GitHubRepo
from core.plugin_list import PluginListEntry, PluginOs, PluginSource
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import URLError

import json
import io
import os
import shutil
import zipfile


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
		with patch.object(plugin_updates.GitHubRepo, 'fetch') as fetch:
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
		self.assertEqual(4, len(result))

	def test_unreadable_metadata_and_missing_entry_are_unknown_source(self):
		with patch.object(
			plugin_updates, 'entry_for_installed', side_effect=[OSError(), None]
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


class ApplyUpdateTest(TestCase):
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

