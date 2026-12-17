"""Tests for minimizing the Transfer queue window like the other tool windows."""

from unittest import TestCase

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QPushButton, QStatusBar, \
	QToolButton, QWidget

from fman.impl.tool_windows import ToolWindows
from fman.impl.transfer_queue import TransferQueue
from fman.impl.transfer_queue_window import TransferQueueWindow


class TransferQueueWindowTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.parent = _Parent()
		self.tool_windows = self.parent.get_tool_windows()
		self.window = TransferQueueWindow(self.parent, TransferQueue())
		self.window.show_queue()
		self.app.processEvents()

	def tearDown(self):
		self.window.hide()

	def test_ctrl_m_minimizes_and_restore_shows_the_window(self):
		self._press_ctrl_m()
		self.assertFalse(self.window.isVisible())
		self.assertEqual(
			[(self.window, 'Transfer queue')], self.tool_windows.minimized())
		self.tool_windows.restore(self.window)
		self.assertTrue(self.window.isVisible())

	def test_minimize_button_is_above_the_list(self):
		button = self.window.findChild(QPushButton, 'tool-window-minimize')
		self.assertLess(
			button.geometry().bottom(), self.window._entries.geometry().top())
		button.click()
		self.assertFalse(self.window.isVisible())

	def test_show_queue_removes_the_minimized_icon(self):
		self._press_ctrl_m()
		self.window.show_queue()
		self.assertTrue(self.window.isVisible())
		self.assertEqual([], self.tool_windows.minimized())
		self.assertEqual([], self.parent.status_bar.findChildren(QToolButton))

	def test_minimize_button_is_not_the_default_button(self):
		button = self.window.findChild(QPushButton, 'tool-window-minimize')
		self.assertFalse(button.isDefault())

	def test_minimize_command_finds_the_window(self):
		self.assertIs(self.window, self.tool_windows.visible_minimizable())

	def _press_ctrl_m(self):
		QTest.keyClick(self.window._entries, Qt.Key_M, Qt.ControlModifier)


class _Parent(QWidget):
	def __init__(self):
		super().__init__()
		self.status_bar = QStatusBar(self)
		self._tool_windows = ToolWindows(self.status_bar)

	def get_tool_windows(self):
		return self._tool_windows
