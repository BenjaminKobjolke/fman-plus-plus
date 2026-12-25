from fman.impl.application_context import DevelopmentApplicationContext
from fman.impl.system_context_menu.settings import SETTING, \
	SystemContextMenuSetting
from fman.impl.util.settings import Settings
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import json


class SystemContextMenuSettingTest(TestCase):
	def setUp(self):
		# Like %APPDATA%/fman, a relocated profile or a portable Data folder.
		self.profile = self.enterContext(TemporaryDirectory())
		self.path = Path(self.profile, 'Local', 'Settings.json')
		self.cancel_menus = Mock()

	def test_off_by_default_without_writing_anything(self):
		self.assertFalse(self._load().is_enabled())
		self.assertFalse(self.path.exists())

	def test_only_true_turns_it_on(self):
		self.path.parent.mkdir()
		for value in (False, None, 1, 'true', [True], {}):
			with self.subTest(value=value):
				self.path.write_text(json.dumps({SETTING: value}))
				self.assertFalse(self._load().is_enabled())
		self.path.write_text(json.dumps({SETTING: True}))
		self.assertTrue(self._load().is_enabled())

	def test_toggle_applies_and_persists_at_once(self):
		setting = self._load()
		self.assertIn('on', setting.toggle())
		self.assertTrue(setting.is_enabled())
		self.assertEqual(
			{'windows_system_context_menu': True},
			json.loads(self.path.read_text())
		)
		self.assertTrue(self._load().is_enabled())
		self.cancel_menus.assert_not_called()
		self.assertIn('off', setting.toggle())
		self.assertFalse(setting.is_enabled())
		self.assertEqual({}, json.loads(self.path.read_text()))
		self.cancel_menus.assert_called_once_with()

	def test_toggle_keeps_other_settings(self):
		self.path.parent.mkdir()
		self.path.write_text(json.dumps({'theme': 'Dark'}))
		setting = self._load()
		setting.toggle()
		setting.toggle()
		self.assertEqual({'theme': 'Dark'}, json.loads(self.path.read_text()))

	def _load(self):
		context = SimpleNamespace()
		context._get_local_data_file = partial(
			DevelopmentApplicationContext._get_local_data_file, context
		)
		with patch(
			'fman.impl.application_context.DATA_DIRECTORY', self.profile
		):
			settings = DevelopmentApplicationContext.local_settings \
				.fget.__wrapped__(context)
		self.assertIsInstance(settings, Settings)
		return SystemContextMenuSetting(settings, self.cancel_menus)
