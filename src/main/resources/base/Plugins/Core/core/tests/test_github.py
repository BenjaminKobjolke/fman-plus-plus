from core.github import GitHubRepo
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError


class DescriptionTest(TestCase):
	def setUp(self):
		self.repo = GitHubRepo({
			'name': 'Plugin', 'full_name': 'someone/Plugin',
			'default_branch': 'main'
		})

	def test_fetches_description_from_raw_default_branch_url(self):
		with patch('core.github._get', return_value=b'# Plugin\n') as get:
			self.assertEqual('# Plugin\n', self.repo.fetch_description())
		get.assert_called_once_with(
			'https://raw.githubusercontent.com/someone/Plugin/main/description.md'
		)

	def test_returns_none_when_description_is_missing(self):
		error = HTTPError('url', 404, 'Not Found', {}, None)
		with patch('core.github._get', side_effect=error):
			self.assertIsNone(self.repo.fetch_description())

	def test_returns_none_when_offline(self):
		with patch('core.github._get', side_effect=URLError('offline')):
			self.assertIsNone(self.repo.fetch_description())

	def test_returns_none_when_description_is_not_utf8(self):
		with patch('core.github._get', return_value=b'\xff'):
			self.assertIsNone(self.repo.fetch_description())
