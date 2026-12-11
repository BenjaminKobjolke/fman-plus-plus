import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QDesktopServices, QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QMessageBox

from fman.impl.scripting.automation import AutomationActions
from fman.impl.widgets import MainWindow, MessageBox


PROJECT_ROOT = Path(__file__).resolve().parents[5]
CORE_PATH = (
	PROJECT_ROOT / 'src' / 'main' / 'resources' / 'base' / 'Plugins' / 'Core'
)
if str(CORE_PATH) not in sys.path:
	sys.path.insert(0, str(CORE_PATH))
DEMO_ID = 55
DEMO_NAME = 'visual-window-glass-transparency'
STILLS = [
	'window-glass-transparency-dark',
	'window-glass-dismissed-dark',
	'window-glass-transparency-light',
	'window-glass-dismissed-light',
]


def _load_fixture():
	path = (
		PROJECT_ROOT / 'tools' / 'create_media' / 'DemoWindowGlass'
		/ 'demo_window_glass' / '__init__.py'
	)
	spec = importlib.util.spec_from_file_location('demo_window_glass', path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class WindowGlassDemoTest(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_demo_is_registered_for_four_qt_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[DEMO_ID]
		self.assertEqual(demo.name, DEMO_NAME)
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'Screenshot'], STILLS,
		)
		for still in STILLS:
			index = next(
				index for index, step in enumerate(demo.steps)
				if getattr(step, 'name', None) == still
			)
			if 'transparency-' in still:
				self.assertEqual(
					demo.steps[index - 2].__class__.__name__, 'Command',
				)
			else:
				self.assertEqual(
					[step.__class__.__name__
					 for step in demo.steps[index - 2:index]],
					['PressKey', 'Pause'],
				)
				self.assertEqual(demo.steps[index - 2].chord, 'Return')
		dismissed_dark = next(
			index for index, step in enumerate(demo.steps)
			if getattr(step, 'name', None) == 'window-glass-dismissed-dark'
		)
		light_theme = next(
		dismissed_dark + 1 + index
			for index, step in enumerate(demo.steps[dismissed_dark + 1:])
			if step.__class__.__name__ == 'Command'
			and step.line == 'select theme'
		)
		self.assertLess(dismissed_dark, light_theme)

		config = json.loads(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'fman.json')
			.read_text(encoding='utf-8')
		)
		entry = next(item for item in config['demos'] if item['id'] == DEMO_ID)
		self.assertEqual(entry['name'], DEMO_NAME)
		self.assertEqual(entry['formats'], [])
		self.assertEqual((entry['width'], entry['height'], entry['fps']),
			(1920, 1080, 2))
		self.assertEqual(entry.get('group'), None)

	def test_fixture_temporarily_supplies_reason_and_restores_query(self):
		fixture = _load_fixture()
		from core.commands import theme
		from fman.impl.window_glass import REASON_NO_TRANSPARENCY
		original_query = theme.get_window_glass_unsupported_reason
		window = object()
		command = fixture.DemoGlassTransparencyAlert(window)
		def exercise_real_query(received_window):
			self.assertIs(received_window, window)
			self.assertEqual(
				theme.get_window_glass_unsupported_reason(),
				REASON_NO_TRANSPARENCY,
			)
		with patch('core.commands.theme.SetWindowGlass',
				side_effect=lambda received_window: lambda:
				exercise_real_query(received_window)) as production_command:
			command()
		production_command.assert_called_once_with(window)
		self.assertIs(theme.get_window_glass_unsupported_reason, original_query)

	def test_fixture_restores_query_when_production_command_raises(self):
		fixture = _load_fixture()
		from core.commands import theme
		from fman.impl.window_glass import REASON_NO_TRANSPARENCY
		original_query = theme.get_window_glass_unsupported_reason
		def fail_after_check(_window):
			self.assertEqual(
				theme.get_window_glass_unsupported_reason(),
				REASON_NO_TRANSPARENCY,
			)
			raise ValueError
		with patch('core.commands.theme.SetWindowGlass',
				side_effect=lambda window: lambda: fail_after_check(window)):
			with self.assertRaises(ValueError):
				fixture.DemoGlassTransparencyAlert(object())()
		self.assertIs(theme.get_window_glass_unsupported_reason, original_query)

	def test_fixture_is_demo_only_and_launch_fails_if_copy_fails(self):
		fixture_path = (
			PROJECT_ROOT / 'tools' / 'create_media' / 'DemoWindowGlass'
			/ 'demo_window_glass' / '__init__.py'
		)
		launcher = (
			PROJECT_ROOT / 'tools' / 'create_media' / 'run_fman_demo.bat'
		).read_text(encoding='utf-8')
		self.assertTrue(fixture_path.is_relative_to(
			PROJECT_ROOT / 'tools' / 'create_media'))
		self.assertIn('if "%1"=="55"', launcher)
		self.assertIn('DemoWindowGlass', launcher)
		self.assertRegex(launcher, r'if errorlevel 1 exit /b 1')

	def test_escape_keeps_alert_open_and_ok_dismisses_without_settings(self):
		self._exercise_real_alert(Qt.Key_Escape)

	def test_real_command_shows_warning_and_ok_does_not_open_settings(self):
		self._exercise_real_alert(QMessageBox.Ok)

	def _exercise_real_alert(self, dismissal):
		from core.commands import theme
		from fman.impl.window_glass import REASON_NO_TRANSPARENCY
		from fman.impl.widgets import MessageBox

		fixture = _load_fixture()
		original_query = theme.get_window_glass_unsupported_reason
		window = MainWindow(self.app, [], None, None, None, None)
		window.resize(600, 400)
		window.show()
		self.addCleanup(window.close)
		self.addCleanup(self.app.processEvents)
		observed = []
		def inspect_alert():
			try:
				dialog = window.get_open_dialog()
				self.assertIsInstance(dialog, MessageBox)
				self.assertEqual(dialog.text(), REASON_NO_TRANSPARENCY)
				self.assertEqual(
					{button.text() for button in dialog.buttons()},
					{'Open settings', 'OK'},
				)
				self.assertEqual(
					dialog.button(QMessageBox.Yes).text(), 'Open settings',
				)
				self.assertEqual(dialog.defaultButton(), dialog.button(QMessageBox.Yes))
				png = AutomationActions(window, None).screenshot_png()
				image = QImage.fromData(png, 'PNG')
				self.assertFalse(image.isNull())
				self.assertGreater(image.width(), 0)
				if dismissal == Qt.Key_Escape:
					QTest.keyClick(dialog, Qt.Key_Escape)
					self.app.processEvents()
					observed.append(
						window.get_open_dialog() is dialog,
					)
					dialog.button(QMessageBox.Ok).click()
				else:
					dialog.button(dismissal).click()
				observed.append(True)
			except Exception as error:
				observed.append(error)
				if window.get_open_dialog() is not None:
					window.get_open_dialog().reject()

		with patch.object(MessageBox, 'show', lambda _dialog: None), \
				patch.object(QDesktopServices, 'openUrl') as open_url, \
				patch.object(theme, 'show_alert', window.show_alert):
			QTimer.singleShot(0, inspect_alert)
			QTimer.singleShot(
				5000,
				lambda: window.get_open_dialog() is not None
				and window.get_open_dialog().reject(),
			)
			fixture.DemoGlassTransparencyAlert(window)()
			self.assertEqual(
				observed,
				[True, True] if dismissal == Qt.Key_Escape else [True],
			)
			open_url.assert_not_called()
			self.assertIsNone(window.get_open_dialog())
			# Verify the fixture's query replacement has ended before another action.
			self.assertIs(theme.get_window_glass_unsupported_reason, original_query)


if __name__ == '__main__':
	unittest.main()
