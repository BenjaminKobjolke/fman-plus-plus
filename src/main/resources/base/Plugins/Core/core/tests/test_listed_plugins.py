from core import listed_plugins
from core.fman_api import FmanApiClient, FmanApiError
from core.fman_api_models import GitHubPluginInfo
from core.github import GitHubRepo
from core.listed_plugins import ListedRepo, fetch_repo, search
from unittest import TestCase
from unittest.mock import Mock, patch


COMMIT = 'a1' * 20


def _info(repo='someone/Plugin', long_description=None):
	return GitHubPluginInfo(
		repo=repo, description='Short summary', stars=3, ref='v1.0',
		commit_sha=COMMIT, long_description=long_description
	)


class ListedRepoTest(TestCase):
	def setUp(self):
		self.client = Mock(spec=FmanApiClient)
		self.repo = ListedRepo(self.client, _info())

	def test_is_a_github_repo_described_by_the_api(self):
		self.assertIsInstance(self.repo, GitHubRepo)
		self.assertEqual('Plugin', self.repo.name)
		self.assertEqual('Short summary', self.repo.description)
		self.assertEqual(3, self.repo.num_stars)
		self.assertEqual(
			'https://api.github.com/repos/someone/Plugin', self.repo.url
		)
		self.assertEqual('v1.0', self.repo.get_latest_release())
		self.assertEqual(COMMIT, self.repo.get_latest_commit())

	def test_listed_version_is_downloaded_by_its_reviewed_commit(self):
		with patch.object(listed_plugins, 'get_bytes', return_value=b'zip') as get:
			self.assertEqual(b'zip', self.repo.download_zipball('v1.0'))
		get.assert_called_once_with(
			'https://github.com/someone/Plugin/archive/%s.zip' % COMMIT
		)

	def test_other_version_is_downloaded_by_its_tag(self):
		# The account's plugin list can name an older version.
		with patch.object(listed_plugins, 'get_bytes') as get:
			self.repo.download_zipball('release/0.9')
		get.assert_called_once_with(
			'https://github.com/someone/Plugin/archive/release/0.9.zip'
		)

	def test_long_description_comes_from_the_detail_request(self):
		self.client.get_github_plugin.return_value = _info(
			long_description='# Details'
		)
		self.assertEqual('# Details', self.repo.fetch_description())
		self.client.get_github_plugin.assert_called_once_with('someone/Plugin')

	def test_missing_long_description_is_none(self):
		self.client.get_github_plugin.return_value = None
		self.assertIsNone(self.repo.fetch_description())
		self.client.get_github_plugin.side_effect = FmanApiError('offline')
		self.assertIsNone(self.repo.fetch_description())


class LookupTest(TestCase):
	def test_search_keeps_the_order_of_the_api(self):
		client = Mock(spec=FmanApiClient)
		client.search_github_plugins.return_value = (_info('b/Two'), _info('a/One'))
		self.assertEqual(
			['Two', 'One'], [repo.name for repo in search(client, 'word')]
		)
		client.search_github_plugins.assert_called_once_with('word')

	def test_fetch_repo_prefers_the_reviewed_version(self):
		with patch.object(listed_plugins, 'FmanApiClient') as client, \
				patch.object(GitHubRepo, 'fetch') as fetch:
			client.return_value.get_github_plugin.return_value = _info()
			repo = fetch_repo('someone/Plugin')
		self.assertIsInstance(repo, ListedRepo)
		fetch.assert_not_called()

	def test_fetch_repo_asks_github_only_for_unlisted_plugins(self):
		with patch.object(listed_plugins, 'FmanApiClient') as client, \
				patch.object(GitHubRepo, 'fetch') as fetch:
			client.return_value.get_github_plugin.return_value = None
			self.assertIs(fetch.return_value, fetch_repo('someone/Private'))
			fetch.assert_called_once_with('someone/Private')

	def test_failing_api_does_not_bypass_the_review(self):
		with patch.object(listed_plugins, 'FmanApiClient') as client, \
				patch.object(GitHubRepo, 'fetch') as fetch:
			client.return_value.get_github_plugin.side_effect = FmanApiError('down')
			with self.assertRaises(FmanApiError):
				fetch_repo('someone/Plugin')
		fetch.assert_not_called()
