"""Tests for the global hotkey check's key presses and command line."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
import global_hotkey_check
from global_hotkey_input import (
	Input, KeyStroke, SystemKeyboard, chord_strokes,
)
from global_hotkey_models import (
	CheckStop, FIXTURE_CHORDS, HotkeyCheckResult, Outcome, Reason,
)
from parser import parser

SESSION_ID = 'a' * 32


class SystemKeyboardTest(TestCase):
	def test_sends_one_balanced_batch(self):
		batches = []
		keyboard = SystemKeyboard(
			send=lambda strokes: batches.append(tuple(strokes)) or len(strokes))
		keyboard.send_chord(FIXTURE_CHORDS[0])
		keys = (0x11, 0x12, 0x10, 0x7A)
		self.assertEqual([(
			*(KeyStroke(key) for key in keys),
			*(KeyStroke(key, True) for key in reversed(keys)))], batches)

	def test_partial_insert_releases_only_the_keys_it_pressed(self):
		strokes = chord_strokes(FIXTURE_CHORDS[0])
		for inserted, expected in (
				(0, []), (2, [0x12, 0x11]), (5, [0x10, 0x12, 0x11]), (7, [0x11])):
			with self.subTest(inserted=inserted):
				batches = []
				def send(batch):
					batches.append(tuple(batch))
					return inserted if len(batches) == 1 else len(batch)
				with self.assertRaises(CheckStop) as raised:
					SystemKeyboard(send=send).send_chord(FIXTURE_CHORDS[0])
				self.assertEqual(Reason.INPUT_BLOCKED, raised.exception.reason)
				self.assertEqual(strokes, batches[0])
				self.assertEqual(
					[(KeyStroke(key, True),) for key in expected], batches[1:])

	def test_reports_a_held_key(self):
		self.assertFalse(
			SystemKeyboard(is_key_down=lambda _key: False).any_key_held())
		self.assertTrue(
			SystemKeyboard(is_key_down=lambda key: key == 0x10).any_key_held())

	@skipUnless(sys.platform == 'win32', 'Windows structure layout')
	def test_input_structure_has_the_size_windows_expects(self):
		import ctypes
		self.assertEqual(40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28,
			ctypes.sizeof(Input))


class GlobalHotkeyCommandTest(TestCase):
	_ARGUMENTS = ['global-hotkey-check', '--session', SESSION_ID,
		'--native-input']

	def test_parser_requires_session_and_native_input(self):
		args = parser().parse_args(self._ARGUMENTS)
		self.assertEqual((SESSION_ID, True, 5000),
			(args.session, args.native_input, args.wait))
		for arguments in (['global-hotkey-check', '--session', SESSION_ID],
				['global-hotkey-check', '--native-input'],
				[*self._ARGUMENTS, '--wait', '0'],
				[*self._ARGUMENTS, '--wait', '60001'],
				[*self._ARGUMENTS, '--chord', 'Ctrl+C']):
			with self.subTest(arguments=arguments), patch('sys.stderr'), \
					self.assertRaises(SystemExit):
				parser().parse_args(arguments)

	def test_fixture_chords_avoid_reserved_keys(self):
		self.assertEqual(['Ctrl+Alt+Shift+F11', 'Ctrl+Alt+Shift+F10',
			'Ctrl+Alt+Shift+F9'], [chord.name for chord in FIXTURE_CHORDS])
		self.assertEqual([0x7A, 0x79, 0x78],
			[chord.function_key for chord in FIXTURE_CHORDS])

	def test_unsupported_platform_is_refused_before_native_use(self):
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui.sys, 'platform', 'darwin'), \
			patch.object(global_hotkey_check, 'NativeDesktop') as native, \
			patch('builtins.print') as output:
			self.assertEqual(1, fman_ui.main(self._ARGUMENTS))
		native.assert_not_called()
		self.assertIn('Windows only', output.call_args.args[0])

	def test_exit_code_follows_the_outcome(self):
		with TemporaryDirectory() as temporary:
			root = Path(temporary)
			(root / fman_ui.SESSION_FILE).write_text('{}', encoding='utf-8')
			session = {'session_id': SESSION_ID, 'profile': str(root / 'profile')}
			for outcome, code in ((Outcome.PASSED, 0), (Outcome.FAILED, 1),
					(Outcome.INCONCLUSIVE, 1)):
				result = HotkeyCheckResult(SESSION_ID, None, outcome)
				with self.subTest(outcome=outcome), \
					patch.object(fman_ui.sys, 'platform', 'win32'), \
					patch.object(fman_ui, '_read_current', return_value=session), \
					patch.object(global_hotkey_check, 'run_global_hotkey_check',
						return_value=result), \
					patch('builtins.print') as output:
					self.assertEqual(code, fman_ui.main(self._ARGUMENTS))
				self.assertEqual(outcome.value,
					json.loads(output.call_args.args[0])['status'])

	def test_driver_loads_without_pywin32(self):
		import subprocess
		code = (
			'import sys\n'
			'sys.path.insert(0, sys.argv[1])\n'
			'for name in ("win32api", "win32gui", "pywintypes"):\n'
			'\tsys.modules[name] = None\n'
			'import global_hotkey_check, global_hotkey_windows, restart\n')
		subprocess.run([sys.executable, '-c', code,
			str(Path(__file__).resolve().parent / 'fman_ui')],
			check=True, timeout=30, env=dict(os.environ))


if __name__ == '__main__':
	main()
