"""
The user's own background image (Settings.json `background_image`) against
the theme's `backgrounds`: the saved entry replaces the theme's images, stays
across a theme switch, and an unusable or cleared one hands control back to
the theme. Same stubs as test_fonts.FontPrecedenceTest.
"""
from fman.impl.background import BACKGROUND_BLUR_SETTING, BACKGROUND_IMAGE_SETTING
from fman.impl.theme_controller import ThemeController, _BACKGROUNDS
from fman.impl.themes import THEME_SETTING
from fman_unittest.impl.test_fonts import _StubContext, _StubSettings
from json import dump
from os import remove
from os.path import join
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

class BackgroundImageSettingTest(TestCase):

	def setUp(self):
		dir_ = TemporaryDirectory()
		self.addCleanup(dir_.cleanup)
		self._dir = dir_.name
		self._theme_image = self._touch('theme.png')
		self._user_image = self._touch('user.png')
		with open(join(self._dir, 'T.json'), 'w') as f:
			dump({'backgrounds': [{'image': 'theme.png'}]}, f)
		self._settings = _StubSettings({THEME_SETTING: 'T'})
		self._controller = ThemeController(
			_StubContext([self._dir], self._settings)
		)
	def test_theme_images_apply_with_nothing_saved(self):
		self.assertEqual([self._theme_image], self._paths())
	def test_saved_entry_replaces_the_theme_images(self):
		self._save_user_image()
		self.assertEqual([self._user_image], self._paths())
	def test_saved_entry_survives_a_theme_switch(self):
		self._save_user_image()
		backgrounds = self._controller._get(_BACKGROUNDS, 'Other')
		self.assertEqual([self._user_image], [b.path for b in backgrounds])
	def test_deleted_saved_image_falls_back_to_the_theme(self):
		self._save_user_image()
		remove(self._user_image)
		with self.assertLogs('fman.impl.background', 'WARNING'):
			self.assertEqual([self._theme_image], self._paths())
	def test_none_brings_the_theme_back(self):
		self._save_user_image()
		self._controller._save(_BACKGROUNDS, None)
		self.assertEqual([self._theme_image], self._paths())
	def test_bad_fit_raises_and_saves_nothing(self):
		with self.assertLogs('fman.impl.background', 'WARNING'):
			with self.assertRaises(ValueError):
				self._controller.set_background_image(
					self._user_image, fit='fill'
				)
		self.assertNotIn(BACKGROUND_IMAGE_SETTING, self._settings)
	def test_saved_blur_reaches_theme_backgrounds(self):
		self._settings[BACKGROUND_BLUR_SETTING] = 30
		self.assertEqual(
			[30], [b.blur for b in self._controller.get_backgrounds()]
		)
		self.assertEqual(30, self._controller.get_background_blur())
	def test_saved_blur_reaches_user_backgrounds(self):
		self._save_user_image()
		self._settings[BACKGROUND_BLUR_SETTING] = 70
		self.assertEqual(
			[70], [b.blur for b in self._controller.get_backgrounds()]
		)
	def test_bad_blur_raises_and_saves_nothing(self):
		with self.assertRaises(ValueError):
			self._controller.set_background_blur(True)
		self.assertNotIn(BACKGROUND_BLUR_SETTING, self._settings)
	def test_clearing_blur_removes_key_and_restores_zero(self):
		with patch.object(self._controller, '_get_appearance'), \
				patch.object(self._controller, '_apply'):
			self._controller.set_background_blur(30)
			self._controller.set_background_blur(None)
			self._controller.set_background_blur(40)
			self._controller.set_background_blur(0)
		self.assertNotIn(BACKGROUND_BLUR_SETTING, self._settings)
		self.assertEqual(0, self._controller.get_background_blur())
	def _save_user_image(self):
		self._settings[BACKGROUND_IMAGE_SETTING] = {
			'image': self._user_image, 'target': 'pane.1', 'fit': 'contain',
			'opacity': 0.3
		}
	def _paths(self):
		return [b.path for b in self._controller.get_backgrounds()]
	def _touch(self, name):
		path = join(self._dir, name)
		with open(path, 'wb') as f:
			f.write(b'not really a PNG')
		return path
