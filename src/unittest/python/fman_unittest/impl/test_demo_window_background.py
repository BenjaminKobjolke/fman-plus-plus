import importlib.util
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch


CONNECTOR_AVAILABLE = (
	importlib.util.find_spec('automated_screenshot_connector') is not None
)
PROJECT_ROOT = Path(__file__).resolve().parents[5]


def _theme_sequence(theme):
	return [
		('PressKey', 'Ctrl+Shift+P'),
		('Command', 'select theme'),
		('Command', theme),
	]


class WindowBackgroundDemoTest(unittest.TestCase):
	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_demo_shows_the_unpainted_window_in_dark_and_light(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[54]
		self.assertEqual(demo.name, 'visual-window-background')
		sequence = [
			(step.__class__.__name__,
			 getattr(step, 'chord', None) or getattr(step, 'line', None)
			 or getattr(step, 'name', None))
			for step in demo.steps
			if step.__class__.__name__ != 'Pause'
		]
		self.assertEqual(sequence, [
			*_theme_sequence('Dark'),
			('ShowUnpaintedWindow', 'window-background-dark'),
			('CloseUnpaintedWindow', None),
			('Screenshot', 'window-background-dark-painted'),
			*_theme_sequence('Windows 11 Light'),
			('ShowUnpaintedWindow', 'window-background-light'),
			('CloseUnpaintedWindow', None),
		])

	def test_demo_is_registered_as_stills_only(self):
		config = json.loads(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'fman.json').read_text()
		)
		entry = next(item for item in config['demos'] if item['id'] == 54)
		self.assertEqual(entry['name'], 'visual-window-background')
		self.assertEqual(entry['formats'], [])


@unittest.skipUnless(os.name == 'nt', 'native windows are Windows-only')
class UnpaintedWindowTest(unittest.TestCase):
	def test_window_has_the_source_class_and_rect(self):
		import win32gui
		from fman.impl.demo_unpainted_window import (
			close_unpainted_window, show_unpainted_window,
		)
		source = self._create_window()
		hwnd = show_unpainted_window(source)
		self.assertTrue(hwnd)
		self.assertEqual(
			win32gui.GetClassName(source), win32gui.GetClassName(hwnd)
		)
		self.assertTrue(win32gui.IsWindowVisible(hwnd))
		self.assertEqual(
			win32gui.GetWindowRect(source), win32gui.GetWindowRect(hwnd)
		)
		close_unpainted_window(hwnd)
		self.assertFalse(win32gui.IsWindow(hwnd))

	def test_failed_create_returns_none_and_warns(self):
		from fman.impl import demo_unpainted_window
		source = self._create_window()
		with patch.object(
			demo_unpainted_window, '_create_window_ex', return_value=None
		), self.assertLogs(demo_unpainted_window.__name__, 'WARNING'):
			self.assertIsNone(
				demo_unpainted_window.show_unpainted_window(source)
			)

	def _create_window(self):
		import win32api
		import win32gui
		instance = win32api.GetModuleHandle(None)
		window_class = win32gui.WNDCLASS()
		window_class.lpszClassName = 'FmanUnpaintedTest%d' % os.getpid()
		window_class.lpfnWndProc = win32gui.DefWindowProc
		window_class.hInstance = instance
		win32gui.RegisterClass(window_class)
		self.addCleanup(
			win32gui.UnregisterClass, window_class.lpszClassName, instance
		)
		hwnd = win32gui.CreateWindow(
			window_class.lpszClassName, 'test', 0, 10, 20, 110, 80,
			0, 0, instance, None
		)
		self.addCleanup(win32gui.DestroyWindow, hwnd)
		return hwnd


if __name__ == '__main__':
	unittest.main()
