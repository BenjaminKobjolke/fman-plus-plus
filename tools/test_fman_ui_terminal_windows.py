"""Tests for bounded native terminal-window observation."""

from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import subprocess
import sys
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

from parser import parser
import terminal_window_check
from terminal_window_check import TopWindow, observe_terminal_windows
import fman_ui


class StandaloneDriverTest(TestCase):
	def test_driver_starts_without_the_fman_package(self):
		driver = Path(__file__).resolve().parent / 'fman_ui' / 'fman_ui.py'
		result = subprocess.run(
			[sys.executable, str(driver), '--help'],
			capture_output=True, check=False, text=True)
		self.assertEqual(0, result.returncode, result.stderr)


class TerminalWindowParserTest(TestCase):
	def test_requires_key_and_explicit_session(self):
		args = parser().parse_args([
			'terminal-window-check', '--key', 'F9', '--session', 'session-1'])
		self.assertEqual(('F9', 'session-1', 15000, 50),
			(args.key, args.session, args.duration, args.interval))

	def test_checks_duration_interval(self):
		with self.assertRaises(SystemExit):
			parser().parse_args(['terminal-window-check', '--key', 'F9',
				'--session', 'x', '--duration', '10'])

	def test_inconclusive_observation_returns_nonzero_json_result(self):
		output = StringIO()
		with patch.object(fman_ui, '_run', return_value={
			'status': 'inconclusive', 'error': 'desktop unavailable'}), \
			redirect_stdout(output):
			code = fman_ui.main([
				'terminal-window-check', '--key', 'Shift+F9', '--session', 'x'])
		self.assertEqual(1, code)
		self.assertIn('desktop unavailable', output.getvalue())


class TerminalWindowDispatchTest(TestCase):
	def test_dispatch_rejects_invalid_window_handles_before_observing(self):
		from dispatch import dispatch
		args = parser().parse_args([
			'terminal-window-check', '--key', 'F9', '--session', 'session-1'])
		for window in ({}, {'hwnd': None}, {'hwnd': 0}, {'hwnd': True},
				{'hwnd': '3'}):
			with self.subTest(window=window), patch(
				'dispatch.guard_input', return_value=None), patch(
				'dispatch.observe_terminal_windows') as observe:
				with self.assertRaisesRegex(RuntimeError, 'window identity'):
					dispatch(args, {'fman_pid': 10, 'fman_start_time': 1,
					'window': window}, lambda *_args: {}, lambda _settle: None)
				observe.assert_not_called()

	def test_dispatch_sends_the_selected_shortcut_once_and_returns_session(self):
		from types import SimpleNamespace
		from dispatch import dispatch
		args = parser().parse_args([
			'terminal-window-check', '--key', 'F9', '--session', 'session-1',
			'--duration', '200', '--interval', '20'])
		with tempfile.TemporaryDirectory() as temp:
			root = Path(temp)
			left, right = root / 'left', root / 'right'
			left.mkdir()
			right.mkdir()
			session = {
				'session_id': 'session-1', 'profile': str(root / 'profile'),
				'left': str(left), 'right': str(right), 'fman_pid': 10,
				'fman_start_time': 1, 'pid': 9, 'window': {'hwnd': 3},
			}
			calls = []
			def api(_session, method, path, payload=None):
				calls.append((method, path, payload))
				if path == '/v1/state':
					return {'panes': [{'path': left.as_uri()}]}
				if path == '/v1/dialog':
					return {'dialog': None}
				return {'ok': True}
			def observe(input_key, **kwargs):
				input_key()
				self.assertEqual(('session-1', 'F9'),
					(kwargs['session_id'], kwargs['key']))
				return SimpleNamespace(to_dict=lambda: {'status': 'detected'})
			with patch('dispatch.observe_terminal_windows', side_effect=observe):
				result = dispatch(args, session, api, lambda _settle: None)
		self.assertEqual({'status': 'detected'}, result)
		self.assertEqual([('POST', '/v1/keys', {'keys': ['F9']})], [
			call for call in calls if call[0] == 'POST'])


class TerminalWindowObservationTest(TestCase):
	def _observe(self, enumeration, input_key=lambda: None, **kwargs):
		entries = iter(enumeration)
		last = enumeration[-1]
		def next_windows():
			try:
				return next(entries)
			except StopIteration:
				return last
		with patch('terminal_window_check.enumerate_top_windows',
				side_effect=next_windows):
			return observe_terminal_windows(
				input_key, target_pid=10, target_created=1,
				target_identity=lambda: (10, 1), duration_ms=100,
				interval_ms=10, visible_fman_hwnd=1,
				session_id='session-1', key='Shift+F9', **kwargs)

	def test_detects_new_terminal_during_interval(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		observed = baseline + [TopWindow(2, 'ConsoleWindowClass', 22, True)]
		result = self._observe([baseline, observed, observed])
		self.assertEqual('detected', result.status)
		self.assertEqual(('session-1', 'Shift+F9'),
			(result.session_id, result.key))
		self.assertEqual(1, len(result.new_terminals))

	def test_preexisting_terminal_is_not_reported(self):
		windows = [TopWindow(1, 'fman', 10, True),
			TopWindow(2, 'ConsoleWindowClass', 22, True)]
		result = self._observe([windows, windows, windows])
		self.assertEqual('not_observed', result.status)
		self.assertEqual((), result.new_terminals)

	def test_handle_reuse_with_different_process_is_new(self):
		baseline = [TopWindow(1, 'fman', 10, True),
			TopWindow(2, 'ConsoleWindowClass', 22, True)]
		observed = [baseline[0], TopWindow(2, 'ConsoleWindowClass', 23, True)]
		result = self._observe([baseline, observed, observed])
		self.assertEqual('detected', result.status)
		self.assertEqual(23, result.new_terminals[0].process_id)

	def test_unrelated_window_keeps_negative_result_inconclusive(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		observed = baseline + [TopWindow(3, 'OtherClass', 31, True)]
		result = self._observe([baseline, observed, baseline])
		self.assertEqual('inconclusive', result.status)
		self.assertEqual(1, len(result.other_new_windows))

	def test_disappearing_terminal_is_retained(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		terminal = TopWindow(2, 'CASCADIA_HOSTING_WINDOW_CLASS', 22, True)
		result = self._observe([baseline, baseline + [terminal], baseline])
		self.assertEqual('detected', result.status)
		self.assertEqual(22, result.new_terminals[0].process_id)

	def test_observation_runs_while_input_request_is_blocked(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		observed = baseline + [TopWindow(2, 'ConsoleWindowClass', 22, True)]
		input_started, release_input = threading.Event(), threading.Event()
		observed_while_blocked = threading.Event()
		def input_key():
			input_started.set()
			if not release_input.wait(5):
				raise TimeoutError('Test did not release the shortcut request.')
		def enumerate_windows():
			if input_started.is_set() and not release_input.is_set():
				observed_while_blocked.set()
				return observed
			return baseline
		with patch('terminal_window_check.enumerate_top_windows',
				side_effect=enumerate_windows):
			result_box = []
			def observe():
				result_box.append(observe_terminal_windows(
					input_key, target_pid=10, target_created=1,
					target_identity=lambda: (10, 1), duration_ms=2000,
					interval_ms=10, visible_fman_hwnd=1))
			worker = threading.Thread(target=observe)
			worker.start()
			try:
				self.assertTrue(input_started.wait(5))
				self.assertTrue(observed_while_blocked.wait(5))
			finally:
				release_input.set()
				worker.join(5)
		self.assertFalse(worker.is_alive())
		self.assertEqual('detected', result_box[0].status, result_box[0].error)

	def test_input_error_stops_and_joins_sampler(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		result = self._observe([baseline, baseline],
			input_key=lambda: (_ for _ in ()).throw(OSError('input failed')))
		self.assertEqual('inconclusive', result.status)
		self.assertIn('input failed', result.error)
		self.assertFalse(any(thread.name == 'terminal-window-observer'
			for thread in threading.enumerate()))

	def test_input_completing_after_interval_is_inconclusive(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		def late_input():
			time.sleep(.15)
		result = self._observe([baseline, baseline], input_key=late_input)
		self.assertEqual('inconclusive', result.status)
		self.assertIn('outside the observation interval', result.error)

	def test_observation_storage_overflow_is_inconclusive(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		observed = baseline + [TopWindow(n, 'OtherClass', n, True)
			for n in range(2, 259)]
		result = self._observe([baseline, observed])
		self.assertEqual('inconclusive', result.status)
		self.assertTrue(result.truncated)
		self.assertEqual(256, len(result.other_new_windows))

	def test_changed_target_identity_is_inconclusive(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		with patch('terminal_window_check.enumerate_top_windows',
			return_value=baseline):
			result = observe_terminal_windows(
				lambda: None, target_pid=10, target_created=1,
				target_identity=lambda: (11, 2), duration_ms=100,
				interval_ms=10, visible_fman_hwnd=1)
		self.assertEqual('inconclusive', result.status)

	def test_hidden_console_host_is_not_observed_as_a_window(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		result = self._observe([baseline, baseline, baseline])
		self.assertEqual('not_observed', result.status)

	def test_enumeration_error_is_inconclusive(self):
		with patch('terminal_window_check.enumerate_top_windows',
			side_effect=OSError('unavailable')):
			result = observe_terminal_windows(
				lambda: None, target_pid=10, target_created=1,
				target_identity=lambda: (10, 1), duration_ms=100,
				interval_ms=10, visible_fman_hwnd=1)
		self.assertEqual('inconclusive', result.status)

	def test_terminal_input_dispatch_is_fenced_and_checks_dialog(self):
		from guards import FENCED_ACTIONS, guard_input
		self.assertIn('terminal-window-check', FENCED_ACTIONS)
		args = parser().parse_args([
			'terminal-window-check', '--key', 'Shift+F9', '--session', 'x'])
		with patch('guards.check_inside_fixtures') as inside, \
			patch('guards.check_no_open_dialog') as dialog:
			guard_input({'profile': 'profile', 'left': 'left', 'right': 'right'},
				args, lambda _session, _method, path: {
					'panes': [{'path': 'file:///left'}]} if path.endswith('state')
				else {'dialog': None})
		self.assertTrue(inside.called)
		self.assertTrue(dialog.called)


@unittest.skipUnless(sys.platform == 'win32', 'requires Windows desktop APIs')
class TerminalWindowWindowsIntegrationTest(TestCase):
	@classmethod
	def setUpClass(cls):
		try:
			import psutil
			import win32gui
		except ImportError as error:
			raise unittest.SkipTest('requires psutil and pywin32: %s' % error)
		cls.psutil = psutil
		cls.win32gui = win32gui

	def _console_window(self, marker):
		deadline = time.monotonic() + 5
		while time.monotonic() < deadline:
			for window in terminal_window_check.enumerate_top_windows():
				if window.class_name == 'ConsoleWindowClass' and \
						self.win32gui.GetWindowText(window.hwnd) == marker:
					return window
			time.sleep(.05)
		self.fail('No visible console window appeared within five seconds.')

	def _target_console(self):
		marker = 'fman-terminal-window-test-target'
		process = subprocess.Popen(
			['cmd.exe', '/c', 'title %s & ping -n 20 127.0.0.1 >nul' % marker],
			creationflags=subprocess.CREATE_NEW_CONSOLE)
		try:
			window = self._console_window(marker)
		except AssertionError as error:
			self._stop(process)
			raise unittest.SkipTest(
				'visible native console is unavailable: %s' % error) from error
		except Exception:
			self._stop(process)
			raise
		created = self.psutil.Process(window.process_id).create_time()
		return process, window, created

	def _observe(self, window, created, input_key):
		return observe_terminal_windows(
			input_key, target_pid=window.process_id,
			target_created=created,
			target_identity=lambda: (
				window.process_id,
				self.psutil.Process(window.process_id).create_time()),
			duration_ms=600, interval_ms=20,
			visible_fman_hwnd=window.hwnd,
			session_id='isolated-integration-session', key='F9')

	def _stop(self, process):
		if process.poll() is None:
			process.terminate()
		try:
			process.wait(timeout=5)
		except subprocess.TimeoutExpired:
			process.kill()
			process.wait(timeout=5)

	def test_detects_controlled_console_outside_target_process(self):
		target, window, created = self._target_console()
		launched = []
		try:
			def launch_console():
				process = subprocess.Popen(
					['cmd.exe', '/c', 'ping -n 20 127.0.0.1 >nul'],
					creationflags=subprocess.CREATE_NEW_CONSOLE)
				launched.append(process)
			result = self._observe(window, created, launch_console)
			self.assertEqual('detected', result.status, result.error)
			self.assertTrue(result.new_terminals)
			self.assertNotEqual(window.process_id,
				result.new_terminals[0].process_id)
		finally:
			for process in launched:
				self._stop(process)
			self._stop(target)

	@unittest.skipUnless(importlib.util.find_spec('winpty'),
		'winpty ConPTY helper unavailable')
	def test_hidden_pseudoconsole_has_a_complete_empty_observation(self):
		target, window, created = self._target_console()
		pty = None
		try:
			import winpty
			pty = winpty.PtyProcess.spawn('cmd.exe')
			result = self._observe(window, created, lambda: None)
			self.assertEqual('not_observed', result.status, result.error)
			self.assertEqual(0, len(result.new_terminals))
		finally:
			if pty is not None:
				pty.close(force=True)
			self._stop(target)
