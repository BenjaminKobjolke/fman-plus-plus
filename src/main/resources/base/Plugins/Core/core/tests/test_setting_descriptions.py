import re
from core.setting_descriptions import SETTING_DESCRIPTIONS
from os import walk
from os.path import dirname, join
from unittest import TestCase

_CORE_DIR = dirname(dirname(__file__))
_TESTS_DIR = dirname(__file__)
_SETTING_CONSTANT = re.compile(r"^\s*_?[A-Z_]+_SETTING\s*=\s*'([^']+)'", re.M)


def _setting_constants():
	keys = set()
	for root, dirs, files in walk(_CORE_DIR):
		if root.startswith(_TESTS_DIR):
			continue
		for name in files:
			if name.endswith('.py'):
				with open(join(root, name), encoding='utf-8') as f:
					keys.update(_SETTING_CONSTANT.findall(f.read()))
	return keys


class SettingDescriptionsTest(TestCase):
	def test_finds_the_setting_constants(self):
		self.assertIn('folder_colors', _setting_constants())

	def test_every_setting_constant_has_a_description(self):
		missing = _setting_constants() - set(SETTING_DESCRIPTIONS)
		self.assertEqual(set(), missing)

	def test_descriptions_are_not_empty(self):
		for key, description in SETTING_DESCRIPTIONS.items():
			self.assertTrue(description.strip(), key)
