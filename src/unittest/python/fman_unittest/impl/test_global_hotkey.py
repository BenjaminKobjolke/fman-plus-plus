import sys
import unittest

if sys.platform != 'win32':
	raise unittest.SkipTest('Windows global hotkeys are only available on Windows')

from ctypes import addressof
from ctypes.wintypes import MSG
from unittest.mock import MagicMock, Mock, patch

from PyQt5.QtCore import Qt

from fman.impl.global_hotkey import (
	GlobalHotkey, MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, SETTING,
	parse_hotkey, set_global_hotkey,
)
from fman.impl.util.settings import Settings


class ParseHotkeyTest(unittest.TestCase):
	def test_supported_chords(self):
		self.assertEqual((MOD_CONTROL | MOD_ALT, ord('F')), parse_hotkey('Ctrl+Alt+F'))
		self.assertEqual((MOD_WIN | MOD_ALT, ord('7')), parse_hotkey('Win+Alt+7'))
		self.assertEqual((MOD_CONTROL | MOD_SHIFT, 0x70), parse_hotkey('Ctrl+Shift+F1'))
		self.assertEqual((MOD_CONTROL, 0x25), parse_hotkey('Ctrl+Left'))

	def test_digit_names_from_the_recorder(self):
		self.assertEqual(
			(MOD_CONTROL | MOD_ALT, ord('7')), parse_hotkey('Ctrl+Alt+Digit7')
		)

	def test_empty_setting(self):
		self.assertIsNone(parse_hotkey(''))

	def test_unsupported_keys_and_modifiers(self):
		for chord in ('Ctrl+Alt+§', 'Ctrl+Alt+Media Play', 'Ctrl+Alt+CapsLock'):
			with self.subTest(chord=chord), self.assertRaises(ValueError):
				parse_hotkey(chord)
		with patch(
			'fman.impl.global_hotkey.parse_chord',
			return_value=(Qt.Key_F, Qt.KeypadModifier),
		), self.assertRaises(ValueError):
			parse_hotkey('Ctrl+F')


class GlobalHotkeyTest(unittest.TestCase):
	def setUp(self):
		self.callback = Mock()
		self.status = Mock()
		self.hotkey = GlobalHotkey(self.callback, self.status)

	def test_empty_setting_does_not_register(self):
		with patch('fman.impl.global_hotkey.windll.user32.RegisterHotKey') as register:
			self.assertIsNone(self.hotkey.register(''))
		register.assert_not_called()

	def test_invalid_key_reports_status_without_registering(self):
		with patch('fman.impl.global_hotkey.windll.user32.RegisterHotKey') as register:
			self.hotkey.register('Ctrl+Alt+§')
		register.assert_not_called()
		self.status.assert_called_once_with('Invalid global hotkey: Ctrl+Alt+§')

	def test_registration_failure_reports_already_registered(self):
		with patch(
			'fman.impl.global_hotkey.windll.user32.RegisterHotKey', return_value=0
		):
			self.hotkey.register('Ctrl+Alt+F')
		self.status.assert_called_once_with(
			'Global hotkey is already in use: Ctrl+Alt+F'
		)

	def test_unregister_only_unregisters_registered_hotkey(self):
		with patch(
			'fman.impl.global_hotkey.windll.user32.RegisterHotKey', return_value=1
		), patch(
			'fman.impl.global_hotkey.windll.user32.UnregisterHotKey'
		) as unregister:
			self.hotkey.register('Ctrl+Alt+F')
			self.hotkey.unregister()
			unregister.assert_called_once()
			unregister.reset_mock()
			self.hotkey.unregister()
			unregister.assert_not_called()

	def _register_f(self):
		with patch(
			'fman.impl.global_hotkey.windll.user32.RegisterHotKey', return_value=1
		):
			self.assertTrue(self.hotkey.register('Ctrl+Alt+F'))

	def test_change_to_taken_chord_re_registers_previous_one(self):
		self._register_f()
		taken = MOD_CONTROL | MOD_ALT, ord('G')
		with patch(
			'fman.impl.global_hotkey.windll.user32.RegisterHotKey',
			side_effect=lambda hwnd, id_, mods, vk: int((mods & 0xFF, vk) != taken),
		) as register, patch('fman.impl.global_hotkey.windll.user32.UnregisterHotKey'):
			self.assertIs(False, self.hotkey.change('Ctrl+Alt+G'))
		self.assertEqual(ord('F'), register.call_args[0][3])

	def test_change_to_invalid_chord_re_registers_previous_one(self):
		self._register_f()
		with patch(
			'fman.impl.global_hotkey.windll.user32.RegisterHotKey', return_value=1
		) as register, patch('fman.impl.global_hotkey.windll.user32.UnregisterHotKey'):
			self.assertIs(False, self.hotkey.change('Ctrl+Alt+§'))
		register.assert_called_once()
		self.assertEqual(ord('F'), register.call_args[0][3])

	def test_change_to_empty_unregisters_without_re_registering(self):
		self._register_f()
		with patch(
			'fman.impl.global_hotkey.windll.user32.RegisterHotKey'
		) as register, patch(
			'fman.impl.global_hotkey.windll.user32.UnregisterHotKey'
		) as unregister:
			self.assertIsNone(self.hotkey.change(''))
		unregister.assert_called_once()
		register.assert_not_called()

	def test_change_without_previous_chord_tries_once(self):
		with patch(
			'fman.impl.global_hotkey.windll.user32.RegisterHotKey', return_value=0
		) as register:
			self.assertIs(False, self.hotkey.change('Ctrl+Alt+G'))
		register.assert_called_once()

	def test_native_event_dispatch_accepts_both_qt_message_types(self):
		msg = MSG()
		msg.message = 0x0312  # WM_HOTKEY
		msg.wParam = 1
		with patch('fman.impl.global_hotkey.QTimer.singleShot') as single_shot:
			for event_type in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
				self.assertEqual(
					(True, 0),
					self.hotkey.nativeEventFilter(event_type, addressof(msg)),
				)
		self.assertEqual(2, single_shot.call_count)
		single_shot.assert_called_with(0, self.callback)

	def test_unrelated_messages_are_not_consumed(self):
		msg = MSG()
		msg.message = 0x1234
		self.assertEqual(
			(False, 0),
			self.hotkey.nativeEventFilter(b'windows_generic_MSG', addressof(msg)),
		)
		self.assertEqual(
			(False, 0),
			self.hotkey.nativeEventFilter(b'windows_other_MSG', addressof(msg)),
		)


class SetGlobalHotkeyTest(unittest.TestCase):
	def setUp(self):
		self.hotkey = Mock(spec=GlobalHotkey)
		self.settings = MagicMock(spec=Settings)
		self.settings.get.return_value = 'Ctrl+Alt+X'
		self.window = MagicMock()
		patcher = patch('fman.impl.global_hotkey.run_in_main_thread', lambda f: f)
		patcher.start()
		self.addCleanup(patcher.stop)

	def _run(self, shortcut):
		with patch(
			'fman.impl.global_hotkey.capture_shortcut', return_value=shortcut
		) as capture:
			set_global_hotkey(self.hotkey, self.settings, self.window)
		return capture

	def test_prompt_names_current_chord(self):
		self.hotkey.change.return_value = True
		capture = self._run('Ctrl+Alt+F')
		self.assertIn('Ctrl+Alt+X', capture.call_args[0][0])

	def test_prompt_says_none_when_unset(self):
		self.settings.get.return_value = ''
		self.hotkey.change.return_value = True
		capture = self._run('Ctrl+Alt+F')
		self.assertIn('none', capture.call_args[0][0])

	def test_accepted_chord_is_saved_and_confirmed(self):
		self.hotkey.change.return_value = True
		self._run('Ctrl+Alt+F')
		self.hotkey.change.assert_called_once_with('Ctrl+Alt+F')
		self.settings.__setitem__.assert_called_once_with(SETTING, 'Ctrl+Alt+F')
		self.settings.flush.assert_called_once_with()
		self.window.show_status_message.assert_called_once_with(
			'Global hotkey set to Ctrl+Alt+F.')

	def test_backspace_removes_the_setting(self):
		self.hotkey.change.return_value = None
		self._run('Backspace')
		self.hotkey.change.assert_called_once_with('')
		self.settings.pop.assert_called_once_with(SETTING)
		self.settings.flush.assert_called_once_with()
		self.window.show_status_message.assert_called_once_with(
			'Global hotkey removed.')

	def test_failed_change_leaves_settings_untouched(self):
		self.hotkey.change.return_value = False
		self._run('Ctrl+Alt+G')
		self.settings.__setitem__.assert_not_called()
		self.settings.pop.assert_not_called()
		self.settings.flush.assert_not_called()
		self.window.show_status_message.assert_not_called()

	def test_cancel_changes_nothing(self):
		self._run(None)
		self.hotkey.change.assert_not_called()
		self.settings.flush.assert_not_called()


if __name__ == '__main__':
	unittest.main()
