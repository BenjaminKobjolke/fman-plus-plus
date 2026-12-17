"""Tests for finding and cleaning up terminal windows opened by demos."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from automated_screenshot_connector.steps import CustomStep, SendKey, flatten
from fman.impl.demo import ScreenStill
from fman.impl.demo_terminal_windows import (
	TERMINAL_WINDOW_CLASSES,
	CloseNewTerminalWindows,
	RaiseNewTerminalWindows,
	RememberTerminalWindows,
	TerminalWindows,
	TopWindow,
	enumerate_top_windows,
	new_terminal_windows,
)


class NewTerminalWindowsTest(TestCase):
	def test_it_accepts_console_and_windows_terminal_windows(self):
		windows = [
			TopWindow(1, 'ConsoleWindowClass', 20, True),
			TopWindow(2, 'CASCADIA_HOSTING_WINDOW_CLASS', 21, True),
		]

		self.assertEqual(
			new_terminal_windows(set(), windows, own_pid=10), windows,
		)
		self.assertEqual(
			TERMINAL_WINDOW_CLASSES,
			frozenset({
				'ConsoleWindowClass',
				'CASCADIA_HOSTING_WINDOW_CLASS',
			}),
		)

	def test_it_rejects_existing_hidden_own_and_unrelated_windows(self):
		windows = [
			TopWindow(1, 'ConsoleWindowClass', 20, True),
			TopWindow(2, 'ConsoleWindowClass', 20, False),
			TopWindow(3, 'ConsoleWindowClass', 10, True),
			TopWindow(4, 'OtherWindowClass', 20, True),
		]

		self.assertEqual(
			new_terminal_windows({1}, windows, own_pid=10), [],
		)


class TerminalWindowsTest(TestCase):
	def test_strict_enumeration_raises_when_pywin32_is_unavailable(self):
		with patch('fman.impl.demo_terminal_windows.win32gui', None), \
			patch('fman.impl.demo_terminal_windows.win32process', None):
			with self.assertRaisesRegex(OSError, 'requires pywin32'):
				enumerate_top_windows()
			self.assertEqual([],
				__import__('fman.impl.demo_terminal_windows',
					fromlist=['_enumerate_top_windows'])._enumerate_top_windows())

	def test_strict_enumeration_propagates_windows_api_failures(self):
		from fman.impl import demo_terminal_windows
		gui = SimpleNamespace(EnumWindows=lambda *_args: (_ for _ in ()).throw(
			OSError('desktop unavailable')))
		with patch.object(demo_terminal_windows, 'win32gui', gui), \
			patch.object(demo_terminal_windows, 'win32process', SimpleNamespace()):
			with self.assertRaisesRegex(OSError, 'desktop unavailable'):
				enumerate_top_windows()

	def test_close_new_closes_only_windows_retained_by_raise_new(self):
		windows = TerminalWindows(own_pid=10)
		before = [TopWindow(1, 'ConsoleWindowClass', 20, True)]
		after = before + [
			TopWindow(2, 'ConsoleWindowClass', 20, True),
			TopWindow(3, 'CASCADIA_HOSTING_WINDOW_CLASS', 21, True),
		]
		raised = []
		shown = []
		activated = []
		closed = []
		win32gui = SimpleNamespace(
			ShowWindow=lambda hwnd, command: shown.append((hwnd, command)),
			SetWindowPos=lambda hwnd, *_args: raised.append(hwnd),
			SetForegroundWindow=lambda hwnd: activated.append(hwnd),
		)
		win32con = SimpleNamespace(
			SWP_NOMOVE=1,
			SWP_NOSIZE=2,
			SWP_NOACTIVATE=4,
			HWND_TOPMOST=-1,
			SW_RESTORE=9,
		)
		win32api = SimpleNamespace(
			PostMessage=lambda hwnd, *_args: closed.append(hwnd),
		)

		with patch(
			'fman.impl.demo_terminal_windows._enumerate_top_windows',
			side_effect=[before, after],
		), patch(
			'fman.impl.demo_terminal_windows.win32gui', win32gui,
		), patch(
			'fman.impl.demo_terminal_windows.win32con', win32con,
		), patch(
			'fman.impl.demo_terminal_windows.win32api', win32api,
		):
			windows.remember()
			self.assertEqual(windows.raise_new(), 2)
			windows.close_new()

		self.assertEqual(raised, [2, 3])
		self.assertEqual(shown, [(2, 9), (3, 9)])
		self.assertEqual(activated, [])
		self.assertEqual(closed, [2, 3])


class TerminalDemoTest(TestCase):
	def test_terminal_demo_requires_and_seeds_the_loopback_unc_share(self):
		root = Path(__file__).resolve().parents[5]
		with (root / 'tools/create_media/fman.json').open(encoding='utf-8') as file:
			config = json.load(file)
		demo = next(demo for demo in config['demos'] if demo['id'] == 35)
		self.assertEqual(demo, {
			'id': 35, 'name': 'terminal-unc', 'fps': 2, 'formats': [],
			'width': 1920, 'height': 1080,
		})
		launcher = (root / 'tools/create_media/run_fman_demo.bat').read_text(
			encoding='utf-8',
		)
		for expected in (
			'if "%1"=="35" set "SHOW_LOCATION_BARS=1"',
			'if "%1"=="35" (',
			'set "NETWORK_LEFT=\\\\localhost\\!LEFT:~0,1!$\\!LEFT:~3!"',
			'!NETWORK_LEFT!',
			'ERROR: !NETWORK_LEFT! is unreachable',
		):
			with self.subTest(expected=expected):
				self.assertIn(expected, launcher)

	def test_demo_35_captures_the_f9_terminal_sequence(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[35]
		self.assertEqual('terminal-unc', demo.name)
		actions = [action for _, action in flatten(demo.steps)]
		remember = next(
			i for i, action in enumerate(actions)
			if isinstance(action, CustomStep)
			and isinstance(action.step, RememberTerminalWindows)
		)
		raise_index = next(
			i for i, action in enumerate(actions)
			if isinstance(action, CustomStep)
			and isinstance(action.step, RaiseNewTerminalWindows)
		)
		self.assertTrue(any(
			isinstance(action, SendKey) and action.chord == 'F9'
			for action in actions[remember + 1:raise_index]
		))
		self.assertTrue(any(
			isinstance(action, CustomStep)
			and isinstance(action.step, ScreenStill)
			and action.step.name == 'terminal-unc-pane'
			for action in actions[:remember]
		))
		self.assertTrue(any(
			isinstance(action, CustomStep)
			and isinstance(action.step, ScreenStill)
			and action.step.name == 'terminal-unc-console'
			and action.step.terminal_window
			for action in actions[raise_index + 1:]
		))
		self.assertIsInstance(actions[-2], CustomStep)
		self.assertIsInstance(actions[-2].step, CloseNewTerminalWindows)
