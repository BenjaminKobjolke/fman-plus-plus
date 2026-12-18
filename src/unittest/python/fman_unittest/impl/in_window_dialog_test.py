"""Focus, positioning and cancellation behavior of in-window dialogs."""

from unittest import TestCase
from unittest.mock import patch

from PyQt5 import sip
from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QLineEdit, QMessageBox, \
	QVBoxLayout, QWidget

from fman.impl.in_window_dialog import Scrim, exec_in_window
from fman.impl.prompt_popup import Prompt
from fman.impl.quicksearch import Quicksearch
from fman.impl.widgets import MainWindow, MessageBox


class InWindowDialogTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.parent = _Window()
		self.parent.resize(600, 400)
		self.edit = QLineEdit(self.parent)
		QVBoxLayout(self.parent).addWidget(self.edit)
		self.parent.show()
		self.app.processEvents()
		self.parent.activateWindow()
		self.edit.setFocus()
		self.app.processEvents()

	def tearDown(self):
		self.parent.close()
		self.app.processEvents()

	def test_dialog_runs_non_modally_as_child_and_returns_result(self):
		dialog = QDialog()
		observed = []
		def check_and_accept():
			observed.append((
				QApplication.activeModalWidget(), dialog.isWindow(),
				dialog.parentWidget() is self.parent
			))
			dialog.accept()
		QTimer.singleShot(0, check_and_accept)
		self.assertEqual(QDialog.Accepted, exec_in_window(dialog, self.parent)[0])
		self.assertEqual([(None, False, True)], observed)

	def test_message_box_does_not_block_window_when_widgets_are_native(self):
		native_child = QWidget(self.parent)
		native_child.setAttribute(Qt.WA_NativeWindow)
		native_child.show()
		native_child.winId()
		self.parent.winId()

		dialog = MessageBox(self.parent, True)
		dialog.setText('Are you sure?')
		dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
		# A real QMessageBox window aborts under Qt's offscreen platform.
		dialog.show = lambda: None
		observed = []
		def check_and_accept():
			observed.append((
				dialog.isModal(), QApplication.modalWindow()
			))
			dialog.accept()
		QTimer.singleShot(0, check_and_accept)
		self.assertEqual(QDialog.Accepted, exec_in_window(dialog, self.parent)[0])
		self.assertEqual([(False, None)], observed)

	def test_message_box_is_shown_non_modally(self):
		dialog = MessageBox(self.parent, True)
		dialog.setText('Are you sure?')
		dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
		# A real QMessageBox window aborts under Qt's offscreen platform.
		dialog.show = lambda: None
		observed = []
		def check_and_accept():
			observed.append((
				dialog.isModal(), QApplication.modalWindow()
			))
			dialog.accept()
		QTimer.singleShot(0, check_and_accept)
		self.assertEqual(QDialog.Accepted, exec_in_window(dialog, self.parent)[0])
		self.assertEqual([(False, None)], observed)

	def test_plain_dialog_gets_the_frameless_outline_style(self):
		dialog = QDialog()
		observed = []
		def check_and_accept():
			observed.append(dialog.property('frameless'))
			dialog.accept()
		QTimer.singleShot(0, check_and_accept)
		self.assertEqual(QDialog.Accepted, exec_in_window(dialog, self.parent)[0])
		self.assertEqual([True], observed)

	def test_message_box_gets_the_frameless_outline_style(self):
		dialog = MessageBox(self.parent, True)
		dialog.setText('Are you sure?')
		dialog.setStandardButtons(QMessageBox.Ok)
		# A real QMessageBox window aborts under Qt's offscreen platform.
		dialog.show = lambda: None
		observed = []
		def check_and_accept():
			observed.append(dialog.property('frameless'))
			dialog.accept()
		QTimer.singleShot(0, check_and_accept)
		self.assertEqual(QDialog.Accepted, exec_in_window(dialog, self.parent)[0])
		self.assertEqual([True], observed)

	def test_escape_rejects_dialog(self):
		dialog = _DialogWithLineEdit()
		QTimer.singleShot(0, lambda: QTest.keyClick(dialog.edit, Qt.Key_Escape))
		self.assertEqual(QDialog.Rejected, exec_in_window(dialog, self.parent)[0])

	def test_scrim_click_rejects_and_scrim_is_removed(self):
		dialog = QDialog()
		def click_scrim():
			QTest.mouseClick(self.parent.findChild(Scrim), Qt.LeftButton)
		QTimer.singleShot(0, click_scrim)
		self.assertEqual(QDialog.Rejected, exec_in_window(dialog, self.parent)[0])
		self.assertIsNone(self.parent.findChild(Scrim))

	def test_parent_resize_updates_scrim_and_dialog_position(self):
		dialog = QDialog()
		dialog.resize(200, 100)
		observed = []
		def resize_and_check():
			self.parent.resize(120, 80)
			self.app.processEvents()
			scrim = self.parent.findChild(Scrim)
			observed.append((scrim.geometry(), dialog.pos()))
			dialog.reject()
		QTimer.singleShot(0, resize_and_check)
		self.assertEqual(QDialog.Rejected, exec_in_window(dialog, self.parent)[0])
		self.assertEqual((self.parent.rect(), dialog.pos()), observed[0])
		self.assertEqual((0, 0), (dialog.x(), dialog.y()))

	def test_dialog_resize_recenters_it_in_parent(self):
		dialog = QDialog()
		dialog.resize(200, 100)
		observed = []
		def resize_and_check():
			dialog.resize(300, 180)
			self.app.processEvents()
			observed.append(dialog.pos())
			dialog.reject()
		QTimer.singleShot(0, resize_and_check)
		self.assertEqual(QDialog.Rejected, exec_in_window(dialog, self.parent)[0])
		self.assertEqual(
			((self.parent.width() - dialog.width()) // 2,
			 (self.parent.height() - dialog.height()) // 2),
			(observed[0].x(), observed[0].y())
		)

	def test_focus_returns_to_widget_focused_before_call(self):
		dialog = QDialog()
		QTimer.singleShot(0, dialog.accept)
		exec_in_window(dialog, self.parent)
		self.assertIs(self.edit, QApplication.focusWidget())

	def test_switch_handoff_reuses_scrim_and_dialog_position(self):
		first = _SwitchingDialog()
		first.move(90, 70)
		QTimer.singleShot(0, first.switching.emit)
		result, handoff = exec_in_window(first, self.parent)
		self.assertEqual(0, result)
		self.assertIsNotNone(handoff)
		self.assertTrue(handoff.scrim.isVisible())
		old_position = first.pos()

		second = QDialog()
		second.resize(first.size())
		observed = []
		def check_handoff():
			observed.append((
				self.parent.findChild(Scrim) is handoff.scrim,
				second.pos(), handoff.scrim.isVisible()
			))
			second.reject()
		QTimer.singleShot(0, check_handoff)
		_, next_handoff = exec_in_window(second, self.parent, handoff)
		first_is_visible = not sip.isdeleted(first) and first.isVisible()

		self.assertIsNone(next_handoff)
		self.assertEqual([(True, old_position, True)], observed)
		self.assertFalse(first_is_visible)
		self.assertIsNone(self.parent.findChild(Scrim))

	def test_handed_off_dialog_survives_deferred_delete_until_next_palette_shows(self):
		window = MainWindow(self.app, [], None, None, None, None)
		window.resize(600, 400)
		window.show()
		self.app.processEvents()

		with patch('fman.impl.widgets.Quicksearch', _SwitchingDialog):
			first = _SwitchingDialog()
			QTimer.singleShot(0, first.switching.emit)
			window.exec_dialog(first)

			QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
			self.assertFalse(sip.isdeleted(first))
			self.assertIs(first, window._quicksearch_handoff.dialog)

			second = _SwitchingDialog()
			QTimer.singleShot(0, second.reject)
			window.exec_dialog(second)

		QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
		self.assertTrue(sip.isdeleted(first))
		self.assertIsNone(window._quicksearch_handoff)
		window.close()
		window.deleteLater()
		self.app.processEvents()

	def test_ending_handoff_without_replacement_cleans_up_dialog_and_scrim(self):
		window = MainWindow(self.app, [], None, None, None, None)
		window.resize(600, 400)
		edit = QLineEdit(window)
		window.show()
		self.app.processEvents()
		window.activateWindow()
		edit.setFocus()
		self.app.processEvents()

		first = _SwitchingDialog()
		QTimer.singleShot(0, first.switching.emit)
		_, handoff = exec_in_window(first, window)
		window._quicksearch_handoff = handoff
		dialog_position = first.pos()

		window.end_quicksearch_handoff()
		self.app.processEvents()
		window.resize(500, 400)
		self.app.processEvents()

		self.assertIsNone(window._quicksearch_handoff)
		self.assertFalse(first.isVisible())
		self.assertEqual(dialog_position, first.pos())
		QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
		self.assertTrue(sip.isdeleted(first))
		self.assertIsNone(handoff.scrim.parent())
		self.assertIs(edit, QApplication.focusWidget())
		window.close()
		window.deleteLater()
		self.app.processEvents()

	def test_ending_handoff_after_dialog_was_deleted_cleans_up_live_resources(self):
		window = MainWindow(self.app, [], None, None, None, None)
		window.resize(600, 400)
		edit = QLineEdit(window)
		window.show()
		self.app.processEvents()
		window.activateWindow()
		edit.setFocus()
		self.app.processEvents()

		first = _SwitchingDialog()
		QTimer.singleShot(0, first.switching.emit)
		_, handoff = exec_in_window(first, window)
		window._quicksearch_handoff = handoff
		first.deleteLater()
		QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
		self.assertTrue(sip.isdeleted(first))

		window.end_quicksearch_handoff()
		self.app.processEvents()

		self.assertIsNone(window._quicksearch_handoff)
		self.assertIsNone(handoff.scrim.parent())
		self.assertIs(edit, QApplication.focusWidget())
		window.close()
		window.deleteLater()
		self.app.processEvents()

	def test_prompt_focus_tab_and_enter_work_when_embedded(self):
		prompt = Prompt(
			self.parent, self.app, {}, 'Name', default='archive.tar.gz',
			selection_start=0, selection_end=7,
			get_completions=lambda _text: ['completed name']
		)
		line_edit = prompt._query
		observed = []
		def type_and_accept():
			# Polled, like the completion below: a loaded machine applies the
			# selection later than a fixed 10 ms wait.
			for _ in range(40):
				QTest.qWait(5)
				if line_edit.hasFocus() and line_edit.selectedText():
					break
			observed.append((line_edit.hasFocus(), line_edit.selectedText()))
			QTest.keyClick(line_edit, Qt.Key_Tab)
			for _ in range(20):
				if line_edit.text() == 'completed name':
					break
				QTest.qWait(5)
			observed.append((line_edit.hasFocus(), line_edit.text()))
			QTest.keyClick(line_edit, Qt.Key_Return)
		QTimer.singleShot(0, type_and_accept)
		self.assertEqual(QDialog.Accepted, exec_in_window(prompt, self.parent)[0])
		self.assertEqual(
			[(True, 'archive'), (True, 'completed name')], observed
		)
		self.assertEqual('completed name', prompt.textValue())


class _Window(QWidget):
	def focusNextPrevChild(self, _next):
		return False


class _DialogWithLineEdit(QDialog):
	def __init__(self):
		super().__init__()
		self.edit = QLineEdit(self)
		QVBoxLayout(self).addWidget(self.edit)


class _SwitchingDialog(QDialog):
	switching = pyqtSignal()
	def close_for_switch(self):
		self.accept()
