"""Exercise demo 56's conflict review across a production theme command."""

import importlib.util
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

from PyQt5.QtCore import QObject, QEventLoop, QTimer, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPalette
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QListWidget

from fman.impl.model.icon_provider import IconProvider
from fman.impl.plugins.command_registry import ApplicationCommandRegistry
from fman.impl.scripting.automation import AutomationActions
from fman.impl.theme import Theme
from fman.impl.theme_controller import ThemeController
from fman.impl.theme_watcher import ThemeWatcher
from fman.impl.themes import THEME_SETTING, load_theme
from fman.impl.util.settings import Settings
from fman.impl.widgets import MainWindow
from fman.url import as_os_path


PROJECT_ROOT = Path(__file__).resolve().parents[5]
RESOURCES = PROJECT_ROOT / 'src' / 'main' / 'resources' / 'base'
CORE_PATH = RESOURCES / 'Plugins' / 'Core'
THEME_DIRS = [str(RESOURCES / 'Themes')]
DARK = 'Dark'
LIGHT = 'Windows 11 Light'
if str(CORE_PATH) not in sys.path:
	sys.path.insert(0, str(CORE_PATH))
FIXTURE_PATH = (
	PROJECT_ROOT / 'tools' / 'create_media' / 'DemoBindingConflicts'
	/ 'demo_binding_conflicts' / '__init__.py'
)


class _CommandSignals(QObject):
	finished = pyqtSignal()


def _load_fixture():
	spec = importlib.util.spec_from_file_location(
		'demo_binding_conflicts', FIXTURE_PATH,
	)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class DemoPluginBindingConflictTransitionTest(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_registry_review_survives_dark_cancel_and_light_review(self):
		from core import plugin_binding_conflicts, plugin_installation
		from core.commands import theme as theme_commands

		fixture = _load_fixture()
		with tempfile.TemporaryDirectory() as temp_root, \
				tempfile.TemporaryDirectory() as thirdparty:
			profile = str(Path(temp_root) / 'fman-demo-profile')
			Path(profile).mkdir()
			window = MainWindow(self.app, [], None, None, None, None)
			window.resize(800, 600)
			window.show()
			self.window = window
			self.addCleanup(window.close)
			self.addCleanup(self.app.processEvents)
			settings_path = Path(profile, 'Local', 'Settings.json')
			context = self._theme_context(window, settings_path)
			context.theme_controller.set_theme(DARK)
			callback = Mock(spec=['before_command', 'after_command'])
			error_handler = Mock(spec=['report'])
			registry = ApplicationCommandRegistry(
				window, error_handler, callback,
			)
			registry.register_command(
				'install sample', fixture.DemoInstallBindingConflictSample,
			)
			registry.register_command('select theme', theme_commands.SelectTheme)
			signals = _CommandSignals()

			def extract_archive(source_url, destination_url):
				archive_path = source_url.removeprefix('zip://')
				destination = as_os_path(destination_url)
				Path(destination).mkdir(parents=True, exist_ok=True)
				with ZipFile(archive_path) as archive:
					archive.extractall(destination)

			def remove_directory(url):
				shutil.rmtree(as_os_path(url))

			with patch.object(fixture, 'DATA_DIRECTORY', profile), \
				patch.dict('os.environ', {
					'FMAN_DEMO_ID': '56',
					'FMAN_DEMO_PROFILE': profile,
					'FMAN_DEMO_REPO_ROOT': str(PROJECT_ROOT),
				}, clear=True), \
				patch.object(plugin_installation,
					'_THIRDPARTY_PLUGINS_DIR', thirdparty), \
				patch.object(plugin_installation, 'exists', return_value=False), \
				patch.object(plugin_installation, 'iterdir', return_value=[]), \
				patch.object(plugin_installation, 'is_dir', return_value=False), \
				patch.object(plugin_installation, 'copy',
					side_effect=extract_archive), \
				patch.object(plugin_installation, 'delete',
					side_effect=remove_directory), \
				patch.object(plugin_binding_conflicts, 'load_json', return_value=[
					{'keys': ['Space'], 'command': 'toggle_selection'},
					{'keys': ['F1'], 'command': 'show_help'},
				]), \
				patch.object(plugin_binding_conflicts,
					'load_user_bindings', return_value=[]), \
				patch.object(plugin_binding_conflicts, 'save_user_bindings') as save, \
				patch.object(plugin_installation, 'load_plugin') as load_plugin, \
				patch.object(plugin_installation, 'unload_plugin'), \
				patch('fman._get_app_ctxt', return_value=context), \
				patch.object(theme_commands, 'show_quicksearch',
					return_value=('', LIGHT)):
				with patch.object(callback, 'after_command',
						side_effect=lambda *_: signals.finished.emit()):
					first = self._run_command(
						registry, signals, interaction='cancel',
					)
					self._assert_presented_in(DARK, first, settings_path)
					self.assertTrue(first['png_bytes'])
					self.assertTrue(first['dismissed_png'])
					self.assertFalse(Path(thirdparty,
						fixture.SAMPLE_PLUGIN_NAME).exists())

					self._wait_for_command(registry, signals)
					self.assertEqual(LIGHT, context.theme_controller.get_theme())

					second = self._run_command(
						registry, signals, interaction='untick-space-cancel',
					)
					self._assert_presented_in(LIGHT, second, settings_path)
					self.assertTrue(second['png_bytes'])
					self.assertTrue(second['dismissed_png'])
					self.assertFalse(Path(thirdparty,
						fixture.SAMPLE_PLUGIN_NAME).exists())
				save.assert_not_called()
			load_plugin.assert_not_called()

	def _theme_context(self, window, settings_path):
		"""The collaborators the real ThemeController switches themes through."""
		self.addCleanup(self.app.setPalette, self.app.palette())
		self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
		# The offscreen window id is no Win32 handle.
		brush = patch('fman.impl.theme_controller.set_window_class_background')
		brush.start()
		self.addCleanup(brush.stop)
		theme = Theme(
			SimpleNamespace(set_style_sheet=self.app.setStyleSheet),
			[str(RESOURCES / 'styles.qss')],
		)
		theme.enable_updates()
		context = SimpleNamespace(
			app=self.app, main_window=window, theme=theme,
			theme_dirs=THEME_DIRS, icon_dirs=[],
			local_settings=Settings(str(settings_path)),
			icon_provider=Mock(spec=IconProvider),
			theme_watcher=Mock(spec=ThemeWatcher),
		)
		context.theme_controller = ThemeController(context)
		return context

	def _assert_presented_in(self, theme_name, observed, settings_path):
		colors = load_theme(theme_name, THEME_DIRS)
		saved = json.loads(settings_path.read_text(encoding='utf-8'))
		self.assertEqual(theme_name, saved[THEME_SETTING])
		self.assertEqual(
			QColor(colors['window_bg']), self.app.palette().color(QPalette.Window)
		)
		# The dialog's margin shows the background styles.qss gives a QDialog.
		self.assertEqual(
			QColor(colors['pane_bg']),
			QImage.fromData(observed['png_bytes']).pixelColor(2, 2),
		)

	def _run_command(self, registry, signals, interaction):
		observed = {
			'png_bytes': b'',
			'dismissed_png': b'',
		}
		loop = QEventLoop()
		finished = False
		interaction_deadline = time.monotonic() + 4.5

		def quit_loop():
			nonlocal finished
			finished = True
			loop.quit()

		signals.finished.connect(quit_loop)

		def interact():
			dialog = self.app.activeModalWidget()
			if dialog is None:
				if not finished and time.monotonic() < interaction_deadline:
					QTimer.singleShot(10, interact)
				return
			items = dialog.findChild(QListWidget)
			self.assertIsNotNone(items)
			self.assertEqual(items.count(), 2)
			self.assertEqual(
				[items.item(i).checkState() for i in range(2)],
				[Qt.Checked, Qt.Checked],
			)
			self.assertEqual(dialog.thread(), self.app.thread())
			observed['png_bytes'] = AutomationActions(
				self._window(), None
			).screenshot_png()
			if interaction == 'untick-space-cancel':
				items.item(0).setCheckState(Qt.Unchecked)
				QTest.qWait(20)
				self.assertEqual(
					[items.item(i).checkState() for i in range(2)],
					[Qt.Unchecked, Qt.Checked],
				)
			dialog.reject()

		QTimer.singleShot(0, interact)
		QTimer.singleShot(5000, loop.quit)
		registry.execute_command('install sample')
		loop.exec_()
		signals.finished.disconnect(quit_loop)
		self.assertTrue(finished, 'command worker did not finish in five seconds')
		self.assertIsNone(self.app.activeModalWidget())
		observed['dismissed_png'] = AutomationActions(
			self._window(), None
		).screenshot_png()
		return observed

	def _wait_for_command(self, registry, signals):
		loop = QEventLoop()
		finished = []
		def quit_loop():
			finished.append(True)
			loop.quit()
		signals.finished.connect(quit_loop)
		QTimer.singleShot(0, lambda: registry.execute_command('select theme'))
		QTimer.singleShot(5000, loop.quit)
		loop.exec_()
		signals.finished.disconnect(quit_loop)
		self.assertTrue(finished, 'theme command worker did not finish')

	def _window(self):
		return self.window


if __name__ == '__main__':
	unittest.main()
