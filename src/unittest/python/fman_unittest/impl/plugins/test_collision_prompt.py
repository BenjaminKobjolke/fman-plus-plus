"""Tests for the dialog that removes one of two clashing plugin copies."""
from fman.impl.console_log import ConsoleLog
from fman.impl.plugins.error import PluginErrorHandler
from fman_unittest.impl.plugins.test_collision import make_plugin
from os.path import join
from PyQt5.QtWidgets import QMessageBox
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch


class CollisionPromptTest(TestCase):
	def test_prompt_waits_for_main_window_and_removes_local_copy(self):
		self.handler.report_plugin_collision('fav', [self.release, self.local])
		self.window.show_alert.assert_not_called()

		self._show_window(QMessageBox.Yes)

		kwargs = self.window.show_alert.call_args.kwargs
		self.assertEqual(QMessageBox.Yes, kwargs['default_button'])
		self.assertEqual(
			'Remove ' + join('User', 'Fav'), kwargs['button_texts'][QMessageBox.Yes]
		)
		self.remove_plugin.assert_called_once_with(self.local)
		self.assertIn("'fav'", self.console_log.entries[-1])
		self.window.show_status_message.assert_called_once()

	def test_second_button_removes_the_other_copy(self):
		self.handler.report_plugin_collision('fav', [self.release, self.local])
		self._show_window(QMessageBox.No)
		self.remove_plugin.assert_called_once_with(self.release)

	def test_keep_both_removes_nothing(self):
		self.handler.report_plugin_collision('fav', [self.release, self.local])
		self._show_window(QMessageBox.Cancel)
		self.remove_plugin.assert_not_called()

	def test_without_release_copy_nothing_is_preselected(self):
		other_local = make_plugin(join(self._tmp.name, 'Other'), 'Fav')
		self.handler.report_plugin_collision('fav', [other_local, self.local])
		self._show_window(QMessageBox.Cancel)
		self.assertEqual(
			QMessageBox.Cancel,
			self.window.show_alert.call_args.kwargs['default_button']
		)

	def test_same_pair_is_asked_about_once(self):
		self.handler.report_plugin_collision('fav', [self.release, self.local])
		self.handler.report_plugin_collision('fav_utils', [self.release, self.local])
		self._show_window(QMessageBox.Cancel)
		self.assertEqual(1, self.window.show_alert.call_count)

	def test_prompt_after_startup_waits_for_the_event_loop(self):
		self._show_window(QMessageBox.Cancel)
		with patch('fman.impl.plugins.error.QTimer.singleShot') as single_shot:
			self.handler.report_plugin_collision('fav', [self.release, self.local])
		self.window.show_alert.assert_not_called()
		single_shot.call_args.args[1]()
		self.window.show_alert.assert_called_once()

	def test_failed_removal_is_reported(self):
		self.remove_plugin.side_effect = OSError('locked')
		self.handler.report_plugin_collision('fav', [self.release, self.local])
		self.window.show_alert.side_effect = [QMessageBox.Yes, QMessageBox.Cancel]
		self.handler.on_main_window_shown(self.window)
		self.assertIn('OSError: locked', self.console_log.entries[-1])
		self.window.show_status_message.assert_not_called()

	def _show_window(self, answer):
		self.window.show_alert.return_value = answer
		self.handler.on_main_window_shown(self.window)

	def setUp(self):
		self._tmp = TemporaryDirectory()
		self.addCleanup(self._tmp.cleanup)
		self.release = make_plugin(
			join(self._tmp.name, 'Third-party'), 'Fav', {'ref': 'v1'}
		)
		self.local = make_plugin(join(self._tmp.name, 'User'), 'Fav')
		self.console_log = ConsoleLog()
		self.remove_plugin = Mock()
		self.handler = PluginErrorHandler(
			Mock(), self.console_log, remove_plugin=self.remove_plugin
		)
		self.window = Mock()
