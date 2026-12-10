from fman.impl.plugins import PluginSupport
from fman.impl.theme_controller import ThemeController
from fman.impl.theme_watcher import ThemeWatcher
from fman.impl.widgets import MainWindow
from os.path import join
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

class ThemeWatcherReloadTest(TestCase):
	def setUp(self):
		self._dir = TemporaryDirectory()
		self._path = join(self._dir.name, 'Mine.json')
		self._pane = MagicMock()
		plugin_support = MagicMock(spec=PluginSupport)
		plugin_support.get_panes.return_value = [self._pane]
		self._ctxt = SimpleNamespace(
			theme_dirs=[self._dir.name],
			theme_controller=MagicMock(spec=ThemeController),
			main_window=MagicMock(spec=MainWindow),
			plugin_support=plugin_support
		)
		self._watcher = ThemeWatcher(self._ctxt)
	def tearDown(self):
		self._dir.cleanup()
	def _write(self, text):
		with open(self._path, 'w', encoding='utf-8') as f:
			f.write(text)
	def _watch(self):
		# The Qt half needs a running QApplication; _reload does not.
		with patch.object(ThemeWatcher, '_watch_path') as watch_path:
			self._watcher.watch('Mine')
		watch_path.assert_called_once_with(self._path)
	def test_broken_file_keeps_the_theme_and_says_why(self):
		self._write('{')
		self._watch()
		self._watcher._reload()
		self._ctxt.theme_controller.set_theme.assert_not_called()
		self._pane.reload.assert_not_called()
		message = self._ctxt.main_window.show_status_message.call_args[0][0]
		self.assertIn('Mine', message)
		self.assertIn('Expecting', message)
	def test_good_file_reapplies_the_theme(self):
		self._write('{"colors": {"pane_bg": "#000000"}}')
		self._watch()
		self._watcher._reload()
		self._ctxt.theme_controller.set_theme.assert_called_once_with('Mine')
		self._pane.reload.assert_called_once_with()
		message = self._ctxt.main_window.show_status_message.call_args[0][0]
		self.assertIn('reloaded', message)
