"""Closing real windows while a Windows action runs; owns a QApplication."""

from fman import NO, YES
from fman.impl.system_context_menu.active_actions import ActiveActions
from fman.impl.system_context_menu.quit_guard import QuitGuard
from fman.impl.system_context_menu.recovery import HelperSupervisor
from fman.impl.widgets import Application
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QWidget
from unittest import TestCase
from unittest.mock import MagicMock, patch


class Window(QWidget):
	def get_panes(self):
		return []


class QuitGuardTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or Application([])

	def setUp(self):
		self.supervisor = MagicMock(
			spec=HelperSupervisor, active_action_count=1
		)
		def close():
			self.supervisor.active_action_count = 0
		self.supervisor.close.side_effect = close
		self.show_alert = MagicMock(return_value=NO)
		self.app._main_window = self.window = Window()
		self.addCleanup(self.window.deleteLater)
		self.quit = MagicMock(side_effect=self.window.close)
		self.guard = QuitGuard(
			self.window, ActiveActions(self.supervisor, self.show_alert),
			self.quit
		)
		self.window.show()

	def test_closes_at_once_without_an_action(self):
		self.supervisor.active_action_count = 0
		self.assertTrue(self.window.close())
		self.app.processEvents()
		self.show_alert.assert_not_called()

	def test_staying_keeps_the_window_and_the_action(self):
		for _ in range(2):
			self.assertFalse(self.window.close())
			self.app.processEvents()
		self.assertEqual(2, self.show_alert.call_count)
		self.assertTrue(self.window.isVisible())
		self.supervisor.close.assert_not_called()
		self.quit.assert_not_called()

	def test_stopping_quits(self):
		self.show_alert.return_value = YES
		self.assertFalse(self.window.close())
		self.app.processEvents()
		self.supervisor.close.assert_called_once_with()
		self.quit.assert_called_once_with()
		self.assertFalse(self.window.isVisible())

	def test_asks_once_at_a_time(self):
		def ask(*_, **__):
			self.assertFalse(self.window.close())
			self.app.processEvents()
			return NO
		self.show_alert.side_effect = ask
		self.window.close()
		self.app.processEvents()
		self.assertEqual(1, self.show_alert.call_count)

	def test_question_is_visible_when_fman_was_in_the_tray(self):
		self.window.hide()
		visible = []
		self.show_alert.side_effect = \
			lambda *_, **__: visible.append(self.window.isVisible()) or NO
		self.assertFalse(self.window.close())
		self.app.processEvents()
		self.assertEqual([True], visible)

	def test_does_not_hold_up_the_end_of_the_windows_session(self):
		with patch.object(QApplication, 'isSavingSession', return_value=True):
			self.assertTrue(self.window.close())
		self.show_alert.assert_not_called()

	def test_application_exit_respects_the_answer(self):
		self.app.setQuitOnLastWindowClosed(False)
		visible = []
		def finish():
			visible.append(self.window.isVisible())
			self.supervisor.active_action_count = 0
			self.app.exit(3)
		QTimer.singleShot(0, self.app.exit)
		QTimer.singleShot(200, finish)
		self.assertEqual(3, self.app.exec())
		self.assertEqual([True], visible)
		self.assertFalse(self.window.isVisible())
