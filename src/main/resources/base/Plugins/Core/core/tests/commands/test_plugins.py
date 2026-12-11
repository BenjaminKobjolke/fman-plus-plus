from core.commands import plugins as plugins_module
from core.github import GitHubRepo
from core.plugin_updates import PluginVersionStatus, VersionState
from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace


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
		self.command._plugin_repos = [self.repo]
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
		command._plugin_repos = [self.repo]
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
		command._plugin_repos = []
		command._installed = {'MissingFromSearch': status}
		command._host_search = MockSearch(())
		command._catalog_results['missing'] = ()

		items = list(command._get_matching_repos('missing'))

		self.assertEqual(['MissingFromSearch'], [item.title for item in items])
		self.assertIn('installed v1 · latest v2', items[0].hint)

	@patch('core.commands.plugins.show_alert')
	@patch('core.commands.plugins.GitHubRepo.fetch')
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
		command._plugin_repos = []
		command._pick_repo = Mock(
			spec=plugins_module.InstallPlugin._pick_repo, return_value=self.repo
		)

		command()

		check_installed.assert_called_once_with(['/plugins/Plugin'])
		offer_update.assert_called_once_with(status, command.window)
		install_zip.assert_not_called()

	@patch('core.commands.plugins._get_thirdparty_plugins', return_value=[])
	def test_install_search_orders_hosts_and_deduplicates(self, _):
		command = plugins_module.InstallPlugin(None)
		command._plugin_repos = [self.repo]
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
		command._plugin_repos = []
		command._pick_repo = Mock(spec=plugins_module.InstallPlugin._pick_repo,
			return_value=repo)

		command()

		record_installation.assert_called_once_with(
			'/plugins/Host', 'https://gitlab.example/team/Host', 'v1',
			source='gitlab'
		)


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
