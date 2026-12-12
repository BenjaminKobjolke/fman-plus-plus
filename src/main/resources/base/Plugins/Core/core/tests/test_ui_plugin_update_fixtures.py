"""Local catalog fixtures are opt-in and confined to the isolated profile."""

from core.fman_api import FmanApiClient, FmanApiError
from core.plugin_catalog import search
from core.ui_plugin_update_fixtures import long_description
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import hashlib
import json
import os
import zipfile


class PluginUpdateFixtureApiTest(TestCase):
	def setUp(self):
		self.temp = TemporaryDirectory()
		self.addCleanup(self.temp.cleanup)
		self.profile = os.path.join(self.temp.name, 'profile')
		self.fixture_directory = os.path.join(
			self.profile, 'Local', 'PluginUpdateFixtures')
		os.makedirs(os.path.join(self.profile, 'Local'))
		with open(os.path.join(self.profile, 'Local', 'Settings.json'),
				'w', encoding='utf-8') as file:
			json.dump({'scripting_api': {'enabled': True, 'automation': True}}, file)
		os.makedirs(os.path.join(self.fixture_directory, 'releases'))
		self.archive = os.path.join(
			self.fixture_directory, 'releases',
			'FmanOutdatedPluginFixture-v2.0.0.zip')
		for name, versions in (
			('FmanOutdatedPluginFixture', ('v2.0.0', 'v3.0.0')),
			('FmanCurrentPluginFixture', ('v2.0.0',)),
		):
			for version in versions:
				archive_path = os.path.join(
					self.fixture_directory, 'releases', '%s-%s.zip' % (name, version))
				with zipfile.ZipFile(archive_path, 'w') as archive:
					archive.writestr(name + '/Plugin.json', '{"ref":%r}' % version)
		self.manifest = os.path.join(self.fixture_directory, 'manifest.json')
		with open(self.manifest, 'w', encoding='utf-8') as file:
			json.dump({'plugins': [self._entry(name, installed, latest, versions)
				for name, installed, latest, versions in (
					('FmanOutdatedPluginFixture', 'v1.0.0', 'v2.0.0',
						('v2.0.0', 'v3.0.0')),
					('FmanCurrentPluginFixture', 'v2.0.0', 'v2.0.0', ('v2.0.0',)),
				)]}, file)
		self.environment = {
			'FMAN_DATA_DIRECTORY': self.profile,
			'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
			'FMAN_UI_PLUGIN_UPDATE_MANIFEST': self.manifest,
		}
		self.session = Mock()
		self.client = FmanApiClient(session=self.session)

	def test_search_releases_and_archive_are_served_from_local_fixture(self):
		with patch.dict(os.environ, self.environment, clear=True):
			plugin, = search(self.client, 'outdated')
			self.assertEqual('FmanOutdatedPluginFixture', plugin.name)
			self.assertEqual('Short fixture description', plugin.description)
			self.assertEqual('v2.0.0', plugin.get_latest_release())
			contents = plugin.download_zipball('v2.0.0')
		with open(self.archive, 'rb') as file:
			self.assertEqual(file.read(), contents)
		self.session.get.assert_not_called()

	def test_long_description_is_only_known_for_active_fixtures(self):
		with patch.dict(os.environ, self.environment, clear=True):
			self.assertEqual('Long fixture description',
				long_description('FmanOutdatedPluginFixture'))
			self.assertIsNone(long_description('FmanShortReadmeFixture'))
		with patch.dict(os.environ, {}, clear=True):
			self.assertIsNone(long_description('FmanOutdatedPluginFixture'))

	def test_existing_description_fixture_merges_into_local_catalog(self):
		environment = dict(self.environment,
			FMAN_UI_PLUGIN_INFO_FIXTURES='1',
			FMAN_UI_PLUGIN_INFO_CATALOG=json.dumps([{
				'name': 'FmanShortReadmeFixture',
				'description': 'Short README contents'
			}, {
				'name': 'FmanLongReadmeFixture',
				'description': 'Long README contents'
			}]))
		with patch.dict(os.environ, environment, clear=True):
			plugins = search(self.client, '')
		self.assertEqual({
			'FmanOutdatedPluginFixture', 'FmanCurrentPluginFixture',
			'FmanShortReadmeFixture', 'FmanLongReadmeFixture',
		}, {plugin.name for plugin in plugins})
		self.assertEqual('Short README contents', next(plugin.description
			for plugin in plugins if plugin.name == 'FmanShortReadmeFixture'))
		self.session.get.assert_not_called()

	def test_unknown_local_plugin_and_release_fail_without_remote_fallback(self):
		with patch.dict(os.environ, self.environment, clear=True):
			with self.assertRaises(FmanApiError):
				self.client.get_catalog_releases('Unknown')
			with self.assertRaises(FmanApiError):
				self.client.download_release(
					'FmanOutdatedPluginFixture', 'v9.0.0')
		self.session.get.assert_not_called()

	def test_invalid_active_manifest_fails_closed(self):
		with open(self.manifest, 'w', encoding='utf-8') as file:
			file.write('{')
		with patch.dict(os.environ, self.environment, clear=True):
			with self.assertRaisesRegex(FmanApiError, 'fixture'):
				self.client.search_catalog('outdated')
		self.session.get.assert_not_called()

	def test_manifest_outside_active_profile_fails_closed(self):
		environment = dict(self.environment,
			FMAN_UI_PLUGIN_UPDATE_MANIFEST=os.path.join(
				self.temp.name, 'other-profile', 'manifest.json'))
		with patch.dict(os.environ, environment, clear=True):
			with self.assertRaisesRegex(FmanApiError, 'does not match'):
				self.client.search_catalog('outdated')
		self.session.get.assert_not_called()

	def test_archive_outside_fixture_directory_is_rejected(self):
		with open(self.manifest, 'w', encoding='utf-8') as file:
			json.dump({'plugins': [{
				'name': 'FmanOutdatedPluginFixture', 'location':
					'https://github.com/fman-plugins/FmanOutdatedPluginFixture',
				'installed_version': 'v1.0.0', 'latest_version': 'v2.0.0',
				'short_description': 'Short', 'long_description': 'Long',
				'releases': [
					{'version': 'v2.0.0', 'archive': '../../secret.zip'},
					{'version': 'v3.0.0', 'archive':
						'releases/FmanOutdatedPluginFixture-v3.0.0.zip'},
				],
			}]}, file)
		with patch.dict(os.environ, self.environment, clear=True):
			with self.assertRaises(FmanApiError):
				self.client.download_release(
					'FmanOutdatedPluginFixture', 'v2.0.0')
		self.session.get.assert_not_called()

	def test_disabled_mode_keeps_existing_catalog_provider(self):
		self.session.get.return_value = _response({'plugins': [{
			'name': 'Remote', 'description': 'From API'
		}]})
		with patch.dict(os.environ, {'FMAN_DATA_DIRECTORY': self.profile}, clear=True):
			plugins = self.client.search_catalog('rem')
		self.assertEqual('Remote', plugins[0].name)
		self.session.get.assert_called_once()

	def test_fixture_activation_requires_scripting_automation(self):
		with open(os.path.join(self.profile, 'Local', 'Settings.json'),
				'w', encoding='utf-8') as file:
			json.dump({'scripting_api': {'enabled': True, 'automation': False}}, file)
		self.session.get.return_value = _response({'plugins': []})
		with patch.dict(os.environ, self.environment, clear=True):
			self.client.search_catalog('outdated')
		self.session.get.assert_called_once()

	@staticmethod
	def _entry(name, installed, latest, versions):
		return {
			'name': name,
			'location': 'https://github.com/fman-plugins/' + name,
			'installed_version': installed,
			'latest_version': latest,
			'short_description': 'Short fixture description',
			'long_description': 'Long fixture description',
			'releases': [{'version': version, 'archive': 'releases/%s-%s.zip' % (
				name, version)} for version in versions],
		}


def _response(data):
	response = Mock()
	response.status_code = 200
	response.headers = {'X-Content-SHA256': hashlib.sha256(b'zip').hexdigest()}
	response.content = b'zip'
	response.json.return_value = data
	response.text = ''
	return response
