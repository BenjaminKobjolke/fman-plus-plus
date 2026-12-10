import json
from core.settings import load_user_json, user_settings_path
from fman import PLATFORM
from os.path import join
from tempfile import TemporaryDirectory
from unittest import TestCase

_FILE = 'Core Settings.json'


class UserSettingsPathTest(TestCase):
	def test_is_the_platform_file_in_the_given_dir(self):
		self.assertEqual(
			join('dir', 'Core Settings (%s).json' % PLATFORM),
			user_settings_path(_FILE, 'dir')
		)


class LoadUserJsonTest(TestCase):
	def _load(self, content):
		with TemporaryDirectory() as tmp:
			if content is not None:
				path = user_settings_path(_FILE, tmp)
				with open(path, 'w', encoding='utf-8') as f:
					f.write(content)
			return load_user_json(_FILE, dict, tmp)

	def test_returns_the_stored_dict(self):
		self.assertEqual(
			{'folder_colors': {}}, self._load(json.dumps({'folder_colors': {}}))
		)

	def test_a_list_gives_an_empty_dict(self):
		self.assertEqual({}, self._load('[1, 2]'))

	def test_invalid_json_gives_an_empty_dict(self):
		self.assertEqual({}, self._load('{not json'))

	def test_no_file_gives_an_empty_dict(self):
		self.assertEqual({}, self._load(None))
