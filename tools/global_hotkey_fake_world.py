"""A simulated desktop and fman for the global hotkey check's tests."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from bounded_wait import Timing
from global_hotkey_check import run_global_hotkey_check
from global_hotkey_models import (
	IN_USE_MESSAGE, ProcessIdentity, REMOVED_MESSAGE, REMOVE_KEY,
	RegistrationProbe, SETTING, SET_MESSAGE, SHORTCUT_DIALOG,
	ShutdownObservation, WindowObservation,
)
from global_hotkey_session import Lifecycle
from global_hotkey_windows import ForegroundWindow, NativeDesktop

SESSION_ID = 'a' * 32
FMAN_HWND, RECEIVER_HWND, USER_HWND = 100, 200, 300
USER_PID = 9


class FakeClock:
	def __init__(self):
		self.now = 0
	def __call__(self):
		return self.now
	def sleep(self, seconds):
		self.now += seconds


class FakeWorld:
	"""One simulated desktop, fman process and settings file."""

	def __init__(self, root):
		self.clock = FakeClock()
		self.root = root
		session_root = root / SESSION_ID
		self.settings_path = session_root / 'profile/Local/Settings.json'
		self.settings_path.parent.mkdir(parents=True)
		self.write_settings({'kept': True})
		for side in ('left', 'right'):
			(session_root / side).mkdir()
		self.session = {
			'session_id': SESSION_ID, 'pid': 10, 'start_time': 1.0,
			'fman_pid': 11, 'fman_start_time': 2.0, 'build': {'commit': 'x'},
			'profile': str(session_root / 'profile'),
			'left': str(session_root / 'left'),
			'right': str(session_root / 'right'),
			'window': {'hwnd': FMAN_HWND}, 'startup_prompts': {'dialog': None},
		}
		self.running = ProcessIdentity(11, 2.0)
		self.fman_chord = None
		self.dialog = None
		self.message_id, self.message = 4, 'Ready'
		self.requests = []
		self.timeouts = []
		self.killed = []
		self.held_chord = None
		self.taken_chords = set()
		self.minimized = False
		self.foreground = USER_HWND
		self.presses = 0
		self.shutdown = {'exit_code': 0, 'forced': False}
		self.lock_events = []
		self.receiver_open = False
		# Switches the tests flip to break one observation.
		self.desktop_available = True
		self.key_held = False
		self.receiver_allowed = True
		self.window_pid = None
		self.answers_dialog = True
		self.removes_shortcut = True
		self.ignores_conflict = False
		self.delivers_input = True
		self.hotkey_after_restart = True
		self.on_restart = lambda: None

	def read_settings(self):
		return json.loads(self.settings_path.read_text(encoding='utf-8'))

	def write_settings(self, settings):
		self.settings_path.write_text(json.dumps(settings), encoding='utf-8')

	def is_taken(self, name):
		return name in self.taken_chords or name == self.fman_chord or (
			self.held_chord is not None and self.held_chord.name == name)

	def _show(self, message):
		self.message_id += 1
		self.message = message

	def _answer_dialog(self, key):
		self.dialog = None
		if key == 'Escape' or not self.answers_dialog:
			return
		settings = self.read_settings()
		if key == REMOVE_KEY:
			if not self.removes_shortcut:
				return
			self.fman_chord = None
			settings.pop(SETTING, None)
			self._show(REMOVED_MESSAGE)
		elif self.is_taken(key) and not self.ignores_conflict:
			self._show(IN_USE_MESSAGE % key)
		else:
			self.fman_chord = settings[SETTING] = key
			self._show(SET_MESSAGE % key)
		self.write_settings(settings)

	def api(self, session, method, path, payload=None, *, timeout):
		self.requests.append((method, path, payload))
		self.timeouts.append(timeout)
		if self.running is None:
			raise URLError('refused')
		if path == '/v1/state':
			return {'panes': [
				{'path': 'file://' + Path(session[side]).as_posix()}
				for side in ('left', 'right')]}
		if path == '/v1/dialog':
			return {'dialog': self.dialog}
		if path == '/v1/status':
			return {'message_id': self.message_id, 'message_text': self.message,
				'shown_at_ms': 1, 'sampled_at_ms': 2,
				'current_text': self.message, 'active': True, 'visible': True}
		if path == '/v1/command':
			self.dialog = {'type': SHORTCUT_DIALOG}
			# The real command answers only after its dialog closed.
			raise TimeoutError('timed out')
		if path == '/v1/keys':
			self._answer_dialog(payload['keys'][0])
			return {'ok': True}
		raise AssertionError(path)

	def identity(self, _session):
		if self.running is None:
			return None
		return self.running.pid, self.running.created

	def restart(self, session, on_stopped):
		self.fman_chord = None
		process, self.running = self.running, None
		on_stopped(ShutdownObservation(
			process, 1.5, self.shutdown['exit_code'], None,
			self.shutdown['forced']))
		self.running = ProcessIdentity(21, 3.0)
		session.update(fman_pid=21, fman_start_time=3.0)
		self.on_restart()
		if self.hotkey_after_restart:
			self.fman_chord = self.read_settings().get(SETTING)
		return {'ok': True}

	def kill(self, pid, created):
		self.killed.append((pid, created))
		self.running = self.fman_chord = None

	# Native side: lock, reservation, receiver, windows and keyboard in one.
	def __enter__(self):
		self.lock_events.append('acquired')
	def __exit__(self, *_exc_info):
		self.lock_events.append('released')

	def reserve(self, chord):
		if self.is_taken(chord.name):
			return False
		self.held_chord = chord
		return True
	def release(self):
		self.held_chord = None
		return True
	def probe(self, chord):
		is_free = not self.is_taken(chord.name)
		return RegistrationProbe(is_free, is_free)

	def open(self):
		self.receiver_open = True
	def close(self):
		self.receiver_open = False
	def take_foreground(self):
		if self.receiver_allowed:
			self.foreground = RECEIVER_HWND
		return self.is_foreground()
	def is_foreground(self):
		return self.foreground == RECEIVER_HWND

	def observe(self, hwnd):
		pid = self.window_pid or (self.running and self.running.pid)
		return WindowObservation(hwnd, pid, True, self.minimized,
			self.foreground == hwnd)
	def minimize(self, _hwnd):
		self.minimized = True
		self.foreground = USER_HWND
	def restore(self, _hwnd):
		self.minimized = False
	def foreground_window(self):
		return ForegroundWindow(self.foreground, USER_PID)
	def restore_foreground(self, original, replaceable):
		if self.foreground in replaceable:
			self.foreground = original.hwnd

	def any_key_held(self):
		return self.key_held
	def send_chord(self, chord):
		self.presses += 1
		if not self.delivers_input or self.fman_chord != chord.name:
			return
		if self.foreground == FMAN_HWND:
			self.minimize(FMAN_HWND)
		else:
			self.minimized = False
			self.foreground = FMAN_HWND

	def run(self):
		native = NativeDesktop(lock=self, reservation=self, receiver=self,
			windows=self, keyboard=self,
			is_available=lambda: self.desktop_available,
			sleep=self.clock.sleep)
		lifecycle = Lifecycle(self.root, self.api, self.restart,
			self.identity, self.kill)
		return run_global_hotkey_check(self.session, lifecycle, native,
			Timing(5, self.clock, native.sleep))


class FakeWorldTestCase(TestCase):
	def setUp(self):
		super().setUp()
		temporary = TemporaryDirectory()
		self.addCleanup(temporary.cleanup)
		self.root = Path(temporary.name).resolve()
		self.world = FakeWorld(self.root)

	def _assert_stops(self, outcome, reason):
		result = self.world.run()
		self.assertEqual((outcome, reason), (result.status, result.reason),
			result.detail)
		self.assertIsNone(self.world.held_chord)
		self.assertFalse(self.world.receiver_open)
		return result
