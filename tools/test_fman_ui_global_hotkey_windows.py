"""Windows adapter tests, plus an opt-in check of a real fman session.

Set FMAN_UI_TEST_NATIVE_HOTKEY=1 to run the real check: it presses keys on the
desktop and briefly takes the foreground.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
from unittest import SkipTest, TestCase, main, skipUnless
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
sys.path.insert(
	0, str(Path(__file__).resolve().parents[1] / 'src' / 'main' / 'python'))
from global_hotkey_input import SystemKeyboard
from global_hotkey_models import (
	CheckStop, FIXTURE_CHORDS, IN_USE_MESSAGE, Reason, REMOVED_MESSAGE,
	RegistrationProbe, REMOVE_KEY, SETTING, SET_MESSAGE,
)
from global_hotkey_windows import (
	CheckLock, ChordReservation, ForegroundWindow, NativeDesktop,
	RECEIVER_TITLE, ReceiverWindow, WindowObserver, input_desktop_available,
	pumping_sleep,
)
from parser import parser

NATIVE_OPT_IN = 'FMAN_UI_TEST_NATIVE_HOTKEY'
_UNAVAILABLE = (
	Reason.DESKTOP_UNAVAILABLE, Reason.KEYS_HELD, Reason.NO_FREE_CHORD,
	Reason.FOREGROUND_DENIED, Reason.FOREGROUND_LOST, Reason.CHECK_RUNNING,
)


def _in_other_thread(action):
	results = []
	thread = Thread(target=lambda: results.append(action()))
	thread.start()
	thread.join(10)
	return results[0]


@skipUnless(sys.platform == 'win32', 'requires Windows')
class NativeAdapterTest(TestCase):
	def test_messages_match_fman(self):
		from fman.impl import global_hotkey
		self.assertEqual(
			(global_hotkey.SETTING, global_hotkey.REMOVE_KEY,
				global_hotkey.SET_MESSAGE, global_hotkey.REMOVED_MESSAGE),
			(SETTING, REMOVE_KEY, SET_MESSAGE, REMOVED_MESSAGE))
		messages = []
		hotkey = global_hotkey.GlobalHotkey(lambda: None, messages.append)
		with patch.object(global_hotkey, 'windll') as windll:
			windll.user32.RegisterHotKey.return_value = 0
			hotkey.register(FIXTURE_CHORDS[0].name)
		self.assertEqual([IN_USE_MESSAGE % FIXTURE_CHORDS[0].name], messages)
		for chord in FIXTURE_CHORDS:
			self.assertEqual((chord.modifiers, chord.function_key),
				global_hotkey.parse_hotkey(chord.name))

	def _free_chord(self, reservation):
		for chord in FIXTURE_CHORDS:
			if reservation.reserve(chord):
				return chord
		raise SkipTest('Other programs use every fixture chord.')

	def test_reservation_conflicts_without_stealing_and_releases(self):
		reservation = ChordReservation()
		self.addCleanup(reservation.release)
		chord = self._free_chord(reservation)
		self.assertEqual(RegistrationProbe(False, False),
			_in_other_thread(lambda: ChordReservation().probe(chord)))
		# The failed attempt must not have taken the chord away.
		self.assertFalse(
			_in_other_thread(lambda: ChordReservation().reserve(chord)))
		reservation.release()
		reservation.release()
		self.assertEqual(RegistrationProbe(True, True),
			_in_other_thread(lambda: ChordReservation().probe(chord)))
		self.assertEqual(RegistrationProbe(True, True), reservation.probe(chord))

	def test_refused_release_is_reported_and_can_be_retried(self):
		import pywintypes
		import win32gui
		reservation = ChordReservation()
		refused = pywintypes.error(5, 'UnregisterHotKey', 'denied')
		with patch.object(win32gui, 'RegisterHotKey'), \
			patch.object(win32gui, 'UnregisterHotKey',
				side_effect=refused) as unregister:
			self.assertEqual(RegistrationProbe(True, False),
				reservation.probe(FIXTURE_CHORDS[0]))
			self.assertFalse(reservation.release())
			unregister.side_effect = None
			self.assertTrue(reservation.release())
			self.assertTrue(reservation.release())
		self.assertEqual(3, unregister.call_count)

	def test_only_one_check_holds_the_lock(self):
		name = 'Local\\fman-ui-test-' + uuid.uuid4().hex
		def try_lock():
			try:
				with CheckLock(name):
					return None
			except CheckStop as stop:
				return stop.reason
		with CheckLock(name):
			self.assertEqual(Reason.CHECK_RUNNING, _in_other_thread(try_lock))
		self.assertIsNone(_in_other_thread(try_lock))

	def test_lock_is_released_after_an_error(self):
		name = 'Local\\fman-ui-test-' + uuid.uuid4().hex
		with self.assertRaises(RuntimeError), CheckLock(name):
			raise RuntimeError('broken')
		with CheckLock(name):
			pass

	def test_receiver_reads_the_real_foreground_window(self):
		import win32gui
		receiver = ReceiverWindow()
		self.assertFalse(receiver.is_foreground())
		with patch.object(win32gui, 'RegisterClass'), \
			patch.object(win32gui, 'CreateWindowEx', return_value=5), \
			patch.object(win32gui, 'IsWindow', return_value=True), \
			patch.object(win32gui, 'DestroyWindow') as destroy, \
			patch.object(win32gui, 'UnregisterClass') as unregister, \
			patch.object(win32gui, 'SetForegroundWindow') as set_foreground, \
			patch.object(win32gui, 'GetForegroundWindow', return_value=6) as front:
			receiver.open()
			self.assertFalse(receiver.take_foreground())
			set_foreground.assert_called_once_with(5)
			front.return_value = 5
			self.assertTrue(receiver.take_foreground())
			set_foreground.assert_called_once()
			receiver.close()
			receiver.close()
		destroy.assert_called_once_with(5)
		unregister.assert_called_once()

	def test_denied_foreground_is_not_retried_by_other_means(self):
		import pywintypes
		import win32gui
		receiver = ReceiverWindow()
		receiver._hwnd = 5
		with patch.object(win32gui, 'GetForegroundWindow', return_value=6), \
			patch.object(win32gui, 'SetForegroundWindow',
				side_effect=pywintypes.error(5, 'SetForegroundWindow', 'denied')):
			self.assertFalse(receiver.take_foreground())

	def test_failed_receiver_leaves_no_window_class_behind(self):
		import win32gui
		receiver = ReceiverWindow()
		with patch.object(
				win32gui, 'CreateWindowEx', side_effect=OSError('failed')), \
				self.assertRaises(OSError):
			receiver.open()
		receiver.close()
		with patch.object(win32gui, 'CreateWindowEx', return_value=0):
			receiver.open()
			receiver.close()

	def test_missing_window_is_not_observed_as_anything(self):
		window = WindowObserver().observe(0)
		self.assertEqual((None, False, False, False), (
			window.pid, window.visible, window.minimized, window.foreground))

	def test_foreground_is_given_back_only_when_still_ours(self):
		import win32gui
		import win32process
		original = ForegroundWindow(7, 70)
		for current, pid, expected in (
				(5, 70, True), (0, 70, True), (8, 70, False), (5, 71, False)):
			with self.subTest(current=current, pid=pid), \
				patch.object(win32gui, 'GetForegroundWindow',
					return_value=current), \
				patch.object(win32gui, 'IsWindow', return_value=True), \
				patch.object(win32process, 'GetWindowThreadProcessId',
					return_value=(1, pid)), \
				patch.object(win32gui, 'SetForegroundWindow') as set_foreground:
				WindowObserver().restore_foreground(original, (5,))
			self.assertEqual(expected, set_foreground.called)

	def test_locked_or_other_desktop_is_unavailable(self):
		import pywintypes
		import win32service
		with patch.object(win32service, 'OpenInputDesktop',
				side_effect=pywintypes.error(5, 'OpenInputDesktop', 'denied')):
			self.assertFalse(input_desktop_available())
		with patch.object(win32service, 'OpenInputDesktop'), \
			patch.object(win32service, 'GetThreadDesktop'), \
			patch.object(win32service, 'GetUserObjectInformation',
				side_effect=['Winlogon', 'Default']):
			self.assertFalse(input_desktop_available())

	def test_waiting_pumps_the_receiver_messages(self):
		import win32gui
		with patch.object(win32gui, 'PumpWaitingMessages') as pump:
			pumping_sleep(0)
		pump.assert_called_once_with()


@skipUnless(sys.platform == 'win32', 'requires Windows')
@skipUnless(os.environ.get(NATIVE_OPT_IN) == '1',
	'set %s=1 to press real keys' % NATIVE_OPT_IN)
class NativeGlobalHotkeyIntegrationTest(TestCase):
	def _driver(self, *arguments, timeout=180):
		completed = subprocess.run(
			[sys.executable, str(
				Path(__file__).resolve().parent / 'fman_ui' / 'fman_ui.py'),
				*arguments],
			capture_output=True, text=True, timeout=timeout)
		self.assertTrue(completed.stdout.strip(), completed.stderr)
		return completed.returncode, json.loads(completed.stdout)

	def _launch(self):
		if not input_desktop_available():
			raise SkipTest('The Windows desktop is locked or disconnected.')
		code, session = self._driver('launch')
		self.assertEqual(0, code, session)
		session_id = session['session_id']
		self.addCleanup(self._close, session_id)
		return session_id

	def _close(self, session_id):
		code, result = self._driver('close', '--session', session_id)
		self.assertEqual(0, code, result)

	def _skip_when_unavailable(self, result):
		print(json.dumps(result, indent=2))
		if result.get('reason') in _UNAVAILABLE:
			raise SkipTest('%(reason)s: %(detail)s' % result)

	def _assert_chord_is_free(self, result):
		chord = next(
			chord for chord in FIXTURE_CHORDS if chord.name == result['chord'])
		self.assertEqual(
			RegistrationProbe(True, True), ChordReservation().probe(chord))

	def test_hotkey_works_before_and_after_a_real_restart(self):
		session_id = self._launch()
		code, result = self._driver('global-hotkey-check',
			'--session', session_id, '--native-input')
		self._skip_when_unavailable(result)
		self.assertEqual((0, 'passed'), (code, result.get('status')), result)
		self.assertEqual(0, result['shutdown']['exit_code'])
		self._assert_chord_is_free(result)

	def test_blocked_input_leaves_no_helper_or_shortcut_behind(self):
		import fman_ui
		import win32gui
		session_id = self._launch()
		blocked = NativeDesktop(keyboard=SystemKeyboard(send=lambda _strokes: 0))
		with patch.object(fman_ui, 'NativeDesktop', return_value=blocked):
			result = fman_ui._run(parser().parse_args([
				'global-hotkey-check', '--session', session_id,
				'--native-input']))
		self._skip_when_unavailable(result)
		self.assertEqual(Reason.INPUT_BLOCKED, result['reason'])
		self.assertTrue(result['cleanup']['shortcut_removed'])
		self._assert_chord_is_free(result)
		self.assertFalse(win32gui.FindWindow(None, RECEIVER_TITLE))


if __name__ == '__main__':
	main()
