"""
The user's own window glass (Settings.json `window_glass`) against the
theme's `glass` key, resolved by ThemeController like opacity. Same stubs as
test_fonts.FontPrecedenceTest. That glass shows the window at opacity 1.0 is
MainWindow's rule and is covered by test_widgets.GlassOpacityTest.
"""
from fman.impl.glass import GLASS_SETTING, LIGHT, MEDIUM, OFF, STRONG
from fman.impl.theme_controller import ThemeController, _GLASS
from fman.impl.themes import THEME_SETTING
from fman.impl.widgets import MainWindow
from fman.impl.window_glass import REASON_OLD_WINDOWS, \
	REASON_TITLE_BAR_HIDDEN
from fman_unittest.impl.test_fonts import _StubContext, _StubSettings
from json import dump
from os.path import join
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

_UNSUPPORTED_REASON = 'fman.impl.theme_controller.unsupported_reason'
_EXECUTOR = 'fman.impl.util.qt.thread.Executor.instance'

class GlassSettingTest(TestCase):

	def test_default_is_off_when_neither_asks(self):
		self.assertEqual(OFF, self._controller(None).get_glass())
	def test_theme_glass_applies_when_the_user_has_none(self):
		self.assertEqual(MEDIUM, self._controller(MEDIUM).get_glass())
	def test_user_glass_beats_the_theme(self):
		self.assertEqual(STRONG, self._controller(MEDIUM, STRONG).get_glass())
	def test_unusable_saved_glass_falls_through_to_the_theme(self):
		self.assertEqual(MEDIUM, self._controller(MEDIUM, 'max').get_glass())
	def test_set_glass_saves_and_applies(self):
		controller = self._controller(None)
		controller.set_glass(LIGHT)
		self.assertEqual(LIGHT, self._settings[GLASS_SETTING])
		self._window.set_glass.assert_called_with(LIGHT)
	def test_none_clears_the_override(self):
		controller = self._controller(MEDIUM, STRONG)
		controller.set_glass(None)
		self.assertNotIn(GLASS_SETTING, self._settings)
		self.assertEqual(MEDIUM, controller.get_glass())
		self._window.set_glass.assert_called_with(MEDIUM)
	def test_invalid_value_raises_and_saves_nothing(self):
		controller = self._controller(None)
		for value in ('max', 1, True):
			with self.subTest(value):
				with self.assertRaises(ValueError):
					controller.set_glass(value)
		self.assertNotIn(GLASS_SETTING, self._settings)
		self._window.set_glass.assert_not_called()
	def test_theme_switch_resolves_glass_for_the_new_theme(self):
		controller = self._controller(None, theme_glass_other=STRONG)
		self.assertEqual(STRONG, controller._get(_GLASS, 'Other'))
	def test_requested_opacity_reaches_the_window(self):
		# The window, not the controller, shows it as 1.0 while glass applies.
		controller = self._controller(MEDIUM)
		with patch(_EXECUTOR) as executor:
			# Run the main-thread hop inline: there is no QApplication here.
			executor.return_value.run_in_thread.side_effect = \
				lambda thread, f, args, kwargs: f(*args, **kwargs)
			controller.set_opacity(0.8)
		self._window.set_opacity.assert_called_with(0.8)
	def test_has_overrides_with_only_a_saved_glass(self):
		self.assertFalse(self._controller(MEDIUM).has_overrides())
		self.assertTrue(self._controller(MEDIUM, LIGHT).has_overrides())
	def test_title_bar_hidden_is_a_reason(self):
		controller = self._controller(None)
		self._window.is_title_bar_visible.return_value = False
		with patch(_UNSUPPORTED_REASON, return_value=None):
			self.assertEqual(
				REASON_TITLE_BAR_HIDDEN, controller.get_glass_unsupported_reason()
			)
	def test_windows_reason_comes_first(self):
		controller = self._controller(None)
		self._window.is_title_bar_visible.return_value = False
		with patch(_UNSUPPORTED_REASON, return_value=REASON_OLD_WINDOWS):
			self.assertEqual(
				REASON_OLD_WINDOWS, controller.get_glass_unsupported_reason()
			)
	def test_no_reason_when_glass_can_apply(self):
		controller = self._controller(None)
		self._window.is_title_bar_visible.return_value = True
		with patch(_UNSUPPORTED_REASON, return_value=None):
			self.assertIsNone(controller.get_glass_unsupported_reason())
	def _controller(self, theme_glass, saved=None, theme_glass_other=None):
		dir_ = TemporaryDirectory()
		self.addCleanup(dir_.cleanup)
		for name, glass in (('T', theme_glass), ('Other', theme_glass_other)):
			with open(join(dir_.name, name + '.json'), 'w') as f:
				dump({} if glass is None else {'glass': glass}, f)
		self._settings = _StubSettings({THEME_SETTING: 'T'})
		if saved is not None:
			self._settings[GLASS_SETTING] = saved
		context = _StubContext([dir_.name], self._settings)
		context.icon_dirs = []
		self._window = MagicMock(spec=MainWindow)
		context.main_window = self._window
		controller = ThemeController(context)
		controller._apply = MagicMock(
			side_effect=lambda appearance: self._window.set_glass(appearance.glass)
		)
		return controller
