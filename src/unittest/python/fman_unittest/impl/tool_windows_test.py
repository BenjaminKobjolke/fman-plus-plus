"""Tests for task progress windows: minimizing, status-bar buttons, margins."""

from fman import Task
from fman.impl.progress_dialog import ProgressDialog
from fman.impl.tool_windows import ToolWindowOptions, ToolWindows, \
	minimize_button, minimize_key_text
from fman.impl.util.qt.thread import is_in_main_thread
from fman.impl.view import ProxyStyle
from fman_unittest.impl.progress_dialog_test import _FakeWorkers, _Worker
from PyQt5.QtGui import QPalette
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QProgressDialog, \
	QStatusBar, QStyle, QStyleFactory, QToolButton, QWidget
from threading import Thread
from unittest import TestCase


class ToolWindowOptionsTest(TestCase):
	def test_default_task_options_preserve_plugin_behavior(self):
		options = ToolWindowOptions.of(type('Task', (), {}))
		self.assertFalse(options.keeps_focus)
		self.assertFalse(options.minimizable)
		self.assertIsNone(options.icon)

	def test_options_read_task_class_attributes(self):
		icon = object()
		task = type('Task', (), {
			'keeps_focus': True, 'minimizable': True, 'icon': icon
		})
		options = ToolWindowOptions.of(task)
		self.assertTrue(options.keeps_focus)
		self.assertTrue(options.minimizable)
		self.assertIs(icon, options.icon)

	def test_tasks_are_minimizable_unless_they_opt_out(self):
		task = Task('Packing')
		self.assertTrue(ToolWindowOptions.of(task).minimizable)
		task.minimizable = False
		self.assertFalse(ToolWindowOptions.of(task).minimizable)


class ToolWindowsTest(TestCase):
	def test_minimize_button_names_its_key(self):
		dialog = QDialog()
		button = minimize_button(dialog, lambda: None)
		self.assertIn(minimize_key_text(), button.toolTip())

	def test_restore_runs_on_main_thread_when_called_from_background_thread(self):
		windows = ToolWindows(QStatusBar())
		dialog = _ThreadCheckingDialog()
		windows.register(dialog, True)
		windows.minimize(dialog, 'Copying files')

		thread = Thread(target=windows.restore, args=(dialog,))
		thread.start()
		while thread.is_alive():
			self.app.processEvents()
		thread.join()

		self.assertTrue(dialog.show_ran_on_main_thread)

	def test_minimize_runs_on_main_thread_when_called_from_background_thread(self):
		windows = ToolWindows(QStatusBar())
		dialog = _ThreadCheckingDialog()
		windows.register(dialog, True)

		thread = Thread(target=windows.minimize, args=(dialog, 'Copying files'))
		thread.start()
		while thread.is_alive():
			self.app.processEvents()
		thread.join()

		self.assertTrue(dialog.hide_ran_on_main_thread)

	def test_minimize_restore_and_remove(self):
		status_bar = QStatusBar()
		windows = ToolWindows(status_bar)
		dialog = QProgressDialog('Copying', 'Cancel', 0, 100)
		windows.register(dialog, True)

		windows.minimize(dialog, 'Copying files')

		self.assertFalse(dialog.isVisible())
		self.assertEqual([(dialog, 'Copying files')], windows.minimized())
		button, = status_bar.findChildren(QToolButton)
		self.assertEqual('Copying files', button.toolTip())
		button.click()
		self.assertTrue(dialog.isVisible())
		self.assertEqual([], windows.minimized())
		self.assertEqual([], status_bar.findChildren(QToolButton))

		windows.minimize(dialog, 'Copying files')
		windows.remove(dialog)
		self.assertEqual([], windows.minimized())
		self.assertEqual([], status_bar.findChildren(QToolButton))

	def test_two_minimized_windows_keep_distinct_titles(self):
		status_bar = QStatusBar()
		windows = ToolWindows(status_bar)
		dialogs = [QProgressDialog('Cancel', 'Cancel', 0, 100)
			for _ in ('Copy', 'Move')]
		for dialog, title in zip(dialogs, ('Copy', 'Move')):
			dialog.setWindowTitle(title)

		for dialog in dialogs:
			windows.register(dialog, True)
			windows.minimize(dialog, dialog.windowTitle())

		self.assertEqual(
			[(dialogs[0], 'Copy'), (dialogs[1], 'Move')], windows.minimized()
		)
		self.assertEqual(
			['Copy', 'Move'],
			[button.toolTip() for button in status_bar.findChildren(QToolButton)]
		)

	def test_visible_minimizable_is_the_most_recently_shown_dialog(self):
		windows = ToolWindows(QStatusBar())
		first = _Dialog()
		second = _Dialog()
		windows.register(first, True)
		windows.register(second, True)
		first.show()
		windows.shown(first)
		second.show()
		windows.shown(second)
		self.app.processEvents()

		self.assertIs(second, windows.visible_minimizable())
		second.hide()
		self.assertIs(first, windows.visible_minimizable())
		first.hide()
		self.assertIsNone(windows.visible_minimizable())

	def test_default_icon_uses_application_style(self):
		status_bar = QStatusBar()
		windows = ToolWindows(status_bar)
		dialog = QProgressDialog('Copying', 'Cancel', 0, 100)
		windows.register(dialog, True)
		windows.minimize(dialog, 'Copying')
		button, = status_bar.findChildren(QToolButton)
		self.assertFalse(button.icon().isNull())

	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])


class DialogMarginsTest(TestCase):
	def test_dialogs_get_equal_extra_layout_margins(self):
		style = ProxyStyle(QStyleFactory.create('Fusion'))
		margins, plain_margins = (
			[style.pixelMetric(metric, None, widget) for metric in (
				QStyle.PM_LayoutLeftMargin, QStyle.PM_LayoutTopMargin,
				QStyle.PM_LayoutRightMargin, QStyle.PM_LayoutBottomMargin
			)]
			for widget in (QDialog(), QWidget())
		)
		for value, base in zip(margins, plain_margins):
			self.assertGreater(value, base)
		self.assertEqual([margins[0]] * 4, margins)

	def test_progress_dialog_content_has_equal_insets(self):
		for workers in (None, _FakeWorkers(_Worker(1), _Worker(2))):
			dialog = ProgressDialog(
				None, 'Copying', 100, QPalette(),
				ToolWindowOptions(False, False, None), ToolWindows(QStatusBar())
			)
			self.addCleanup(dialog.hide)
			if workers is None:
				label = dialog.findChild(QLabel)
				label_top = label.contentsMargins().top()
			else:
				dialog.show_workers(workers)
				label = dialog._workers_label
				label_top = label.layout().contentsMargins().top()
			dialog.show()
			QApplication.processEvents()
			bar = dialog._bar
			cancel = dialog._cancel_button
			left = bar.x()
			self.assertEqual(left, label.y() + label_top)
			self.assertEqual(left, dialog.width() - bar.x() - bar.width())
			self.assertEqual(left, dialog.height() - cancel.y() - cancel.height())

	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])


class _Dialog:
	minimizable = True

	def __init__(self):
		self._visible = False
		self._shown_at = 0

	def show(self):
		self._visible = True
		self._shown_at += 1

	def hide(self):
		self._visible = False

	def isVisible(self):
		return self._visible

	def shown_at(self):
		return self._shown_at


class _ThreadCheckingDialog:
	def __init__(self):
		self.show_ran_on_main_thread = None
		self.hide_ran_on_main_thread = None

	def show(self):
		self.show_ran_on_main_thread = is_in_main_thread()

	def hide(self):
		self.hide_ran_on_main_thread = is_in_main_thread()
