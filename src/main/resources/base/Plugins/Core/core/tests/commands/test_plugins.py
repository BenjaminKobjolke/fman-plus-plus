from core.commands import plugins as plugins_module
from core.fman_api import FmanApiError
from core.github import GitHubRepo
from core.plugin_updates import PluginVersionStatus, VersionState
from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace

import json
import os
from tempfile import TemporaryDirectory


def _repo(name='Plugin'):
	return GitHubRepo({
		'name': name, 'full_name': 'someone/' + name, 'default_branch': 'main',
		'description': 'Short summary', 'stargazers_count': 3,
		'url': 'https://api.github.com/repos/someone/' + name
	})


class PickRepoTest(TestCase):
	def setUp(self):
		self.repo = _repo()
		self.command = plugins_module.InstallPlugin(None)
		self.command._listed_plugins[''] = (self.repo,)
		patchers = [
			patch.object(plugins_module, 'show_quicksearch'),
			patch.object(plugins_module, 'show_plugin_info'),
			patch.object(plugins_module, 'StatusMessage'),
		]
		self.quicksearch, self.show_info, _ = [p.start() for p in patchers]
		for patcher in patchers:
			self.addCleanup(patcher.stop)

	def test_install_on_info_screen_returns_picked_repo(self):
		self.quicksearch.return_value = ('plug', self.repo)
		self.show_info.return_value = True
		self.command.window = Mock()
		self.command.window.get_panes.return_value = [Mock()]
		with patch.object(self.repo, 'fetch_description', return_value='# Details'), \
				patch.object(plugins_module, 'effective_font_size', return_value=12):
			self.assertIs(self.repo, self.command._pick_repo())
		self.show_info.assert_called_once_with('Plugin', '# Details', 12)
		self.quicksearch.assert_called_once_with(
			self.command._get_matching_repos, query=''
		)

	def test_back_reopens_picker_with_previous_query(self):
		self.quicksearch.side_effect = [('plug', self.repo), ('plugin', self.repo)]
		self.show_info.side_effect = [False, True]
		with patch.object(self.repo, 'fetch_description', return_value='# Details'):
			self.assertIs(self.repo, self.command._pick_repo())
		self.assertEqual(2, self.quicksearch.call_count)
		self.assertEqual('', self.quicksearch.call_args_list[0].kwargs['query'])
		self.assertEqual('plug', self.quicksearch.call_args_list[1].kwargs['query'])

	def test_picker_cancel_does_not_show_info_screen(self):
		self.quicksearch.return_value = None
		self.assertIsNone(self.command._pick_repo())
		self.show_info.assert_not_called()

	def test_missing_description_uses_fallback_markdown(self):
		self.quicksearch.return_value = ('', self.repo)
		self.show_info.return_value = True
		with patch.object(self.repo, 'fetch_description', return_value=None):
			self.command._pick_repo()
		markdown = self.show_info.call_args.args[1]
		self.assertIn('# Plugin', markdown)
		self.assertIn('Short summary', markdown)
		self.assertIn('No description available', markdown)

	def test_installed_plugin_found_by_search_shows_both_versions(self):
		command = plugins_module.InstallPlugin(None)
		command._listed_plugins[''] = (self.repo,)
		command._installed = {'Plugin': _installed_status(self.repo)}
		command._host_search = MockSearch(())
		command._catalog_results[''] = ()

		items = list(command._get_matching_repos(''))

		self.assertEqual(1, len(items))
		self.assertIn('installed v1 · latest v2', items[0].hint)

	def test_installed_plugin_missing_from_search_is_appended(self):
		repo = _repo('MissingFromSearch')
		status = _installed_status(repo, 'MissingFromSearch')
		command = plugins_module.InstallPlugin(None)
		command._listed_plugins['missing'] = ()
		command._installed = {'MissingFromSearch': status}
		command._host_search = MockSearch(())
		command._catalog_results['missing'] = ()

		items = list(command._get_matching_repos('missing'))

		self.assertEqual(['MissingFromSearch'], [item.title for item in items])
		self.assertIn('installed v1 · latest v2', items[0].hint)

	@patch('core.commands.plugins.show_alert')
	@patch('core.commands.plugins.fetch_repo')
	@patch('core.commands.plugins.StatusMessage')
	@patch('core.commands.plugins._get_thirdparty_plugins', return_value=[])
	@patch('core.commands.plugins.install_zip', return_value='/plugins/Plugin')
	@patch('core.commands.plugins.load_installed_plugin', return_value=False)
	def test_plugin_without_release_does_not_fall_back_to_commit(
			self, load_installed_plugin, install_zip, get_plugins,
			status_message, fetch, show_alert):
		repo = _repo()
		repo.get_latest_release = Mock(
			spec=['get_latest_release'], side_effect=LookupError
		)
		repo.get_latest_commit = Mock(
			spec=['get_latest_commit'], return_value='v2'
		)
		repo.download_zipball = Mock(
			spec=['download_zipball'], return_value=b'zip'
		)
		fetch.return_value = repo
		command = plugins_module.InstallPlugin(None)

		command(github_repo='someone/Plugin')

		show_alert.assert_called_once_with(
			"Plugin 'Plugin' has no released versions."
		)
		repo.get_latest_commit.assert_not_called()

	@patch(
		'core.commands.plugins._get_thirdparty_plugins',
		return_value=['/plugins/Plugin']
	)
	@patch('core.commands.plugins.check_installed')
	@patch('core.commands.plugins.offer_update', create=True)
	@patch('core.commands.plugins.install_zip')
	def test_picking_installed_plugin_offers_update_without_installing(
			self, install_zip, offer_update, check_installed, _):
		status = _installed_status(self.repo)
		check_installed.return_value = (status,)
		command = plugins_module.InstallPlugin(None)
		command._listed_plugins[''] = ()
		command._pick_repo = Mock(
			spec=plugins_module.InstallPlugin._pick_repo, return_value=self.repo
		)

		command()

		check_installed.assert_called_once_with(['/plugins/Plugin'])
		offer_update.assert_called_once_with(status, command.window)
		install_zip.assert_not_called()

	def test_search_is_sent_to_the_api_once_per_query(self):
		command = self._command_without_other_sources('flat')
		with patch.object(
			plugins_module, 'search_listed', return_value=(self.repo,)
		) as search:
			first, second = (
				list(command._get_matching_repos('flat')) for _ in range(2)
			)
		search.assert_called_once_with(command._client, 'flat')
		self.assertEqual(['Plugin'], [item.title for item in first])
		self.assertEqual(len(first), len(second))

	def test_plugin_found_by_its_description_is_shown_without_highlight(self):
		command = self._command_without_other_sources('summary', 'lug in')
		command._listed_plugins['summary'] = (self.repo,)
		command._listed_plugins['lug in'] = (self.repo,)
		item, = command._get_matching_repos('summary')
		self.assertEqual([], item.highlight)
		item, = command._get_matching_repos('lug in')
		self.assertEqual([1, 2, 3, 4, 5], item.highlight)

	def test_unreachable_api_shows_an_alert_instead_of_the_picker(self):
		command = plugins_module.InstallPlugin(None)
		with patch.object(
			plugins_module, 'search_listed', side_effect=FmanApiError('offline')
		), patch.object(plugins_module, 'show_alert') as show_alert:
			command()
		show_alert.assert_called_once_with(
			'Could not fetch available plugins: offline.'
		)
		self.quicksearch.assert_not_called()

	def test_failed_search_while_typing_is_tried_again(self):
		command = self._command_without_other_sources('flat')
		with patch.object(
			plugins_module, 'search_listed',
			side_effect=[FmanApiError('offline'), (self.repo,)]
		):
			self.assertEqual([], list(command._get_matching_repos('flat')))
			self.assertEqual(1, len(list(command._get_matching_repos('flat'))))

	def test_unreachable_api_stops_installing_a_named_repo(self):
		command = plugins_module.InstallPlugin(None)
		with patch.object(
			plugins_module, 'fetch_repo', side_effect=FmanApiError('offline')
		), patch.object(plugins_module, 'show_alert') as show_alert:
			command(github_repo='someone/Plugin')
		show_alert.assert_called_once_with(
			'Could not fetch someone/Plugin: offline.'
		)

	def _command_without_other_sources(self, *queries):
		command = plugins_module.InstallPlugin(None)
		command._host_search = MockSearch(())
		for query in queries:
			command._catalog_results[query] = ()
		return command

	@patch('core.commands.plugins._get_thirdparty_plugins', return_value=[])
	def test_install_search_orders_hosts_and_deduplicates(self, _):
		command = plugins_module.InstallPlugin(None)
		command._listed_plugins[''] = (self.repo,)
		command._host_search = MockSearch((
			_host_repo('HostPlugin', 'GitLab · 3 ★'),
			_host_repo('Plugin', 'Codeberg · 2 ★'),
		))
		command._catalog_results[''] = (
			_host_repo('CatalogPlugin', 'fman catalog'),
			_host_repo('HostPlugin', 'Duplicate catalog'),
		)

		items = list(command._get_matching_repos(''))

		self.assertEqual(['Plugin', 'HostPlugin', 'CatalogPlugin'], [
			item.title for item in items
		])
		self.assertEqual('GitLab · 3 ★', items[1].hint)

	@patch('core.commands.plugins.show_alert')
	@patch('core.commands.plugins.load_installed_plugin', return_value=True)
	@patch('core.commands.plugins.record_installation')
	@patch('core.commands.plugins.install_zip', return_value='/plugins/Host')
	@patch('core.commands.plugins.StatusMessage')
	@patch('core.commands.plugins.check_installed', return_value=())
	def test_install_records_other_host_source_and_location(
			self, check_installed, status, install_zip, record_installation,
			load_installed_plugin, show_alert):
		repo = _host_repo('Host', 'GitLab · 3 ★', source='gitlab')
		repo.get_latest_release = Mock(spec=['get_latest_release'],
			return_value='v1')
		repo.download_zipball = Mock(spec=['download_zipball'],
			return_value=b'zip')
		command = plugins_module.InstallPlugin(None)
		command._listed_plugins[''] = ()
		command._pick_repo = Mock(spec=plugins_module.InstallPlugin._pick_repo,
			return_value=repo)

		command()

		record_installation.assert_called_once_with(
			'/plugins/Host', 'https://gitlab.example/team/Host', 'v1',
			source='gitlab'
		)

	def test_fixture_install_search_skips_github_and_configured_hosts(self):
		with TemporaryDirectory() as profile:
			local = os.path.join(profile, 'Local')
			os.makedirs(local)
			with open(os.path.join(local, 'Settings.json'), 'w',
					encoding='utf-8') as file:
				json.dump({'scripting_api': {
					'enabled': True, 'automation': True}}, file)
			fixture_dir = os.path.join(local, 'PluginUpdateFixtures')
			releases_dir = os.path.join(fixture_dir, 'releases')
			os.makedirs(releases_dir)
			manifest = os.path.join(fixture_dir, 'manifest.json')
			fixtures = (
				('FmanOutdatedPluginFixture', 'v1.0.0', 'v2.0.0',
					('v2.0.0', 'v3.0.0')),
				('FmanCurrentPluginFixture', 'v2.0.0', 'v2.0.0', ('v2.0.0',)),
			)
			entries = []
			for name, installed, latest, versions in fixtures:
				entry_releases = []
				for version in versions:
					archive = '%s-%s.zip' % (name, version)
					with open(os.path.join(releases_dir, archive), 'wb') as file:
						file.write(b'zip')
					entry_releases.append({
						'version': version, 'archive': 'releases/' + archive,
					})
				entries.append({
					'name': name,
					'location': 'https://github.com/fman-plugins/' + name,
					'installed_version': installed, 'latest_version': latest,
					'short_description': 'Short', 'long_description': 'Long',
					'releases': entry_releases,
				})
			with open(manifest, 'w', encoding='utf-8') as file:
				json.dump({'plugins': entries}, file)
			thirdparty = os.path.join(
				profile, 'Plugins', 'Third-party', 'FmanOutdatedPluginFixture')
			os.makedirs(thirdparty)
			with open(os.path.join(thirdparty, 'Plugin.json'), 'w',
					encoding='utf-8') as file:
				json.dump({'source': 'catalog', 'location':
					'https://github.com/fman-plugins/FmanOutdatedPluginFixture',
					'ref': 'v1.0.0'}, file)
			environment = {
				'FMAN_DATA_DIRECTORY': profile,
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': manifest,
			}
			with patch.dict(os.environ, environment, clear=True), \
				patch.object(plugins_module, 'search_listed',
					side_effect=AssertionError('plugin list used')), \
				patch.object(plugins_module, 'configured_hosts',
					side_effect=AssertionError('host discovery used')), \
				patch.object(plugins_module, '_get_thirdparty_plugins',
					return_value=[thirdparty]), \
				patch.object(plugins_module, 'check_installed', return_value=()), \
				patch.object(plugins_module, 'show_quicksearch') as quicksearch:
				quicksearch.return_value = None
				command = plugins_module.InstallPlugin(None)
				command()
				items = list(quicksearch.call_args.args[0](''))
		self.assertEqual([
			'FmanOutdatedPluginFixture', 'FmanCurrentPluginFixture',
		],
			[item.title for item in items])


def _host_repo(name, hint, source='forgejo'):
	return SimpleNamespace(
		name=name, description=name, num_stars=3, hint=hint, source=source,
		location='https://gitlab.example/team/' + name
	)


class MockSearch:
	def __init__(self, repos):
		self.repos = repos

	def search(self, query):
		return self.repos


def _installed_status(repo, name='Plugin'):
	return PluginVersionStatus(
		name, '/plugins/' + name, 'v1', 'v2',
		VersionState.UPDATE_AVAILABLE, repo
	)
