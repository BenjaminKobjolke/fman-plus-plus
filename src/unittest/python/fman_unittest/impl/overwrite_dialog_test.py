import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from fman.impl.dialog_title import DialogTitle
from fman.impl.overwrite_dialog import (
	BUTTON_LABELS, FileDetails, OverwriteChoice, OverwriteDialog
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QGridLayout, QLabel, QWidget
from fman.impl.in_window_dialog import exec_in_window
from unittest import TestCase
from unittest.mock import patch


_APP = QApplication.instance() or QApplication([])


class OverwriteDialogTest(TestCase):
	def setUp(self):
		self.dialog = OverwriteDialog(None, 'report.txt exists.', None)

	def tearDown(self):
		self.dialog.close()

	def test_title_is_visible(self):
		self.dialog.show()
		title = self.dialog.findChild(DialogTitle)
		self.assertTrue(title.isVisible())
		self.assertEqual('File already exists', title.text())

	def test_buttons_are_grouped_in_four_rows(self):
		choices = (
			(OverwriteChoice.OVERWRITE, OverwriteChoice.OVERWRITE_ALL),
			(OverwriteChoice.RENAME, OverwriteChoice.KEEP_BOTH),
			(OverwriteChoice.KEEP_BOTH_ALL, OverwriteChoice.SKIP_ALL),
			(OverwriteChoice.SKIP, OverwriteChoice.ABORT),
		)
		self.assertEqual(len(choices), len(self.dialog.button_rows))
		for row in self.dialog.button_rows:
			self.assertIsNotNone(row.itemAt(0).spacerItem())
			self.assertIsNotNone(row.itemAt(row.count() - 1).spacerItem())
		for row, row_choices in zip(self.dialog.button_rows, choices):
			self.assertEqual(
				[self.dialog.buttons[choice] for choice in row_choices],
				[row.itemAt(index).widget() for index in range(1, row.count() - 1)],
			)

	def test_right_and_left_move_in_reading_order_and_wrap(self):
		self.dialog.show()
		QApplication.processEvents()
		overwrite = self.dialog.buttons[OverwriteChoice.OVERWRITE]
		overwrite_all = self.dialog.buttons[OverwriteChoice.OVERWRITE_ALL]
		rename = self.dialog.buttons[OverwriteChoice.RENAME]
		abort = self.dialog.buttons[OverwriteChoice.ABORT]

		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Right)
		self.assertTrue(overwrite_all.hasFocus())
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Right)
		self.assertTrue(rename.hasFocus())

		overwrite.setFocus()
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Left)
		self.assertTrue(abort.hasFocus())
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Right)
		self.assertTrue(overwrite.hasFocus())

	def test_down_and_up_keep_the_column(self):
		self.dialog.show()
		QApplication.processEvents()
		overwrite_all = self.dialog.buttons[OverwriteChoice.OVERWRITE_ALL]
		keep_both = self.dialog.buttons[OverwriteChoice.KEEP_BOTH]
		skip_all = self.dialog.buttons[OverwriteChoice.SKIP_ALL]
		abort = self.dialog.buttons[OverwriteChoice.ABORT]

		overwrite_all.setFocus()
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Down)
		self.assertTrue(keep_both.hasFocus())
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Down)
		self.assertTrue(skip_all.hasFocus())
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Down)
		self.assertTrue(abort.hasFocus())
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Down)
		self.assertTrue(overwrite_all.hasFocus())

		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Up)
		self.assertTrue(abort.hasFocus())
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Up)
		self.assertTrue(skip_all.hasFocus())

	def test_enter_presses_the_focused_button(self):
		self.dialog.show()
		QApplication.processEvents()
		QTest.keyClick(QApplication.focusWidget(), Qt.Key_Down)
		button = self.dialog.buttons[OverwriteChoice.RENAME]
		self.assertTrue(button.hasFocus())
		QTest.keyClick(button, Qt.Key_Return)
		self.assertEqual(OverwriteChoice.RENAME, self.dialog.choice)
		self.assertEqual(QDialog.Accepted, self.dialog.result())

	def test_in_window_dialog_moves_focus_and_enters_selected_choice(self):
		parent = QWidget()
		parent.resize(800, 600)
		parent.show()
		dialog = OverwriteDialog(parent, 'exists', None)
		result = {}

		def navigate_dialog():
			focus = parent.focusWidget()
			result['initial_focus'] = focus
			result['starts_on_overwrite'] = (
				focus is dialog.buttons[OverwriteChoice.OVERWRITE]
			)
			QTest.keyClick(focus, Qt.Key_Down)
			focus = parent.focusWidget()
			result['down_focus'] = focus
			QTest.keyClick(focus, Qt.Key_Right)
			focus = parent.focusWidget()
			result['right_focus'] = focus
			QTest.keyClick(focus, Qt.Key_Return)
			result['choice'] = dialog.choice
			if dialog.isVisible():
				dialog.reject()

		try:
			QTimer.singleShot(0, navigate_dialog)
			result['dialog_result'] = exec_in_window(dialog, parent)[0]
			self.assertTrue(result['starts_on_overwrite'])
			self.assertIs(
				dialog.buttons[OverwriteChoice.RENAME], result['down_focus']
			)
			self.assertIs(
				dialog.buttons[OverwriteChoice.KEEP_BOTH], result['right_focus']
			)
			self.assertEqual(OverwriteChoice.KEEP_BOTH, result['choice'])
			self.assertEqual(QDialog.Accepted, result['dialog_result'])
		finally:
			parent.close()

	def test_each_button_returns_its_choice(self):
		for choice in OverwriteChoice:
			with self.subTest(choice=choice):
				dialog = OverwriteDialog(None, 'exists', None)
				dialog.buttons[choice].click()
				self.assertEqual(QDialog.Accepted, dialog.result())
				self.assertEqual(choice, dialog.choice)
				dialog.close()

	def test_keep_both_labels_preserve_custom_rename_and_skip(self):
		self.assertEqual('&Rename', BUTTON_LABELS['RENAME'])
		self.assertEqual('Keep &both', BUTTON_LABELS['KEEP_BOTH'])
		self.assertEqual('Keep both &all', BUTTON_LABELS['KEEP_BOTH_ALL'])
		self.assertEqual('&Skip', BUTTON_LABELS['SKIP'])
		self.assertEqual('S&kip all', BUTTON_LABELS['SKIP_ALL'])

	def test_escape_returns_abort(self):
		QTest.keyClick(self.dialog, Qt.Key_Escape)
		self.assertEqual(OverwriteChoice.ABORT, self.dialog.choice)
		self.assertEqual(QDialog.Rejected, self.dialog.result())

	def test_overwrite_is_default_and_focused(self):
		button = self.dialog.buttons[OverwriteChoice.OVERWRITE]
		self.assertTrue(button.isDefault())
		self.dialog.show()
		QApplication.processEvents()
		self.assertTrue(button.hasFocus())

	def test_details_show_marks_and_optional_versions(self):
		details = (
			FileDetails('1 KB', 'Jan 1', '1.0.0.0'),
			FileDetails('2 KB', 'Jan 2', '2.0.0.0', True, True),
		)
		dialog = OverwriteDialog(None, 'exists', details)
		labels = [label.text() for label in dialog.findChildren(QLabel)]
		self.assertIn('2 KB (larger)', labels)
		self.assertIn('Jan 2 (newer)', labels)
		self.assertIn('1.0.0.0', labels)
		self.assertEqual(1, len(dialog.findChildren(QGridLayout)))
		dialog.close()

	def test_version_row_is_absent_when_no_versions_exist(self):
		details = (FileDetails('1 B', 'Today'), FileDetails('2 B', 'Yesterday'))
		dialog = OverwriteDialog(None, 'exists', details)
		labels = [label.text() for label in dialog.findChildren(QLabel)]
		self.assertNotIn('Version', labels)
		dialog.close()

	def test_absent_details_show_no_grid(self):
		self.assertEqual(0, len(self.dialog.findChildren(QGridLayout)))
		self.assertIn('report.txt exists.', [
			label.text() for label in self.dialog.findChildren(QLabel)
		])


class OverwriteDialogMacShortcutTest(TestCase):
	# Qt has no mnemonics on macOS, though the theme underlines them, so
	# Cmd+letter stands in for Alt+letter there, as in MessageBox.
	def setUp(self):
		patcher = patch('fman.impl.overwrite_dialog.is_mac', return_value=True)
		patcher.start()
		self.addCleanup(patcher.stop)
		self.dialog = OverwriteDialog(None, 'report.txt exists.', None)
		self.addCleanup(self.dialog.close)
		self.dialog.show()
		QApplication.processEvents()

	def _press(self, key):
		QTest.keyClick(QApplication.focusWidget(), key, Qt.ControlModifier)

	def test_unique_letter_presses_its_button(self):
		self._press(Qt.Key_S)
		self.assertEqual(OverwriteChoice.SKIP, self.dialog.choice)
		self.assertEqual(QDialog.Accepted, self.dialog.result())

	def test_shared_letter_moves_focus_between_its_buttons(self):
		buttons = self.dialog.buttons
		self._press(Qt.Key_A)
		self.assertTrue(buttons[OverwriteChoice.OVERWRITE_ALL].hasFocus())
		self._press(Qt.Key_A)
		self.assertTrue(buttons[OverwriteChoice.KEEP_BOTH_ALL].hasFocus())
		self._press(Qt.Key_A)
		self.assertTrue(buttons[OverwriteChoice.OVERWRITE_ALL].hasFocus())
		self.assertTrue(self.dialog.isVisible())

	def test_other_letters_do_nothing(self):
		self._press(Qt.Key_Z)
		self.assertTrue(self.dialog.isVisible())

	def test_not_active_off_mac(self):
		with patch('fman.impl.overwrite_dialog.is_mac', return_value=False):
			self._press(Qt.Key_S)
		self.assertTrue(self.dialog.isVisible())
