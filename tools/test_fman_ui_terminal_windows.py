"""Tests for bounded native terminal-window observation."""

import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

from parser import parser
from terminal_window_check import TopWindow, observe_terminal_windows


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


class TerminalWindowObservationTest(TestCase):
	def test_detects_new_terminal_during_interval(self):
		baseline = [TopWindow(1, 'fman', 10, True)]
		observed = baseline + [TopWindow(2, 'ConsoleWindowClass', 22, True)]
		with patch('terminal_window_check.enumerate_top_windows',
				side_effect=[baseline, observed, observed]), \
			patch('terminal_window_check.time.sleep'):
			result = observe_terminal_windows(
				lambda: None, target_pid=10, target_created=1,
				target_identity=lambda: (10, 1), duration_ms=100,
				interval_ms=10, visible_fman_hwnd=1)
		self.assertEqual('detected', result.status)
		self.assertEqual(1, len(result.new_terminals))

	def test_enumeration_error_is_inconclusive(self):
		with patch('terminal_window_check.enumerate_top_windows',
			side_effect=OSError('unavailable')):
			result = observe_terminal_windows(
				lambda: None, target_pid=10, target_created=1,
				target_identity=lambda: (10, 1), duration_ms=100,
				interval_ms=10, visible_fman_hwnd=1)
		self.assertEqual('inconclusive', result.status)
