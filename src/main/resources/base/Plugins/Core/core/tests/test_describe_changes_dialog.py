"""Exercise the preview decisions with real Qt widgets."""
from collections.abc import Callable
from unittest import TestCase
from unittest.mock import patch

from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel, QLineEdit, QListWidget, QPushButton

from core.change_planner import ChangePlan, PlannedChange, SkippedChange
from core.describe_changes_dialog import (
	ApplyDescribedChanges, DescribeChangesDialog, RefineDescribedChanges,
	show_describe_changes_dialog,
)
from core.described_changes import ChangeOperation, ChangeOperationType


_RENAME = PlannedChange(
	ChangeOperation(ChangeOperationType.RENAME, 'a.jpg', 'dated_a.jpg', False),
	'file://trip/a.jpg', 'file://trip/dated_a.jpg',
)
_MOVE = PlannedChange(
	ChangeOperation(ChangeOperationType.MOVE, 'a.pdf', 'docs/a.pdf', True),
	'file://trip/a.pdf', 'file://backup/docs/a.pdf',
)
_DELETE = PlannedChange(
	ChangeOperation(ChangeOperationType.DELETE, 'old.tmp', None, False),
	'file://trip/old.tmp', None,
)
_SKIPPED = SkippedChange(
	ChangeOperation(ChangeOperationType.COPY, 'x.txt', '../x\n.txt', False),
	'The target must be a valid relative path.',
)
_PLAN = ChangePlan((_RENAME, _MOVE, _DELETE), (_SKIPPED,))


class DescribeChangesDialogTest(TestCase):
	"""Check preview rows, keyboard behavior and the presenter's result."""

	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def test_accepted_rows_are_checked_and_skipped_row_is_disabled(self) -> None:
		with patch('core.describe_changes_dialog.is_windows', return_value=True):
			dialog = self._dialog()
		rows = dialog.findChild(QListWidget)
		self.assertEqual(4, rows.count())
		for index, text in enumerate((
			'rename  a.jpg > dated_a.jpg',
			'move  a.pdf > other pane: docs/a.pdf',
			'delete  old.tmp > Recycle Bin',
		)):
			row = rows.item(index)
			self.assertEqual(text, row.text())
			self.assertEqual(Qt.Checked, row.checkState())
			self.assertTrue(row.flags() & Qt.ItemIsUserCheckable)

		skipped = rows.item(3)
		self.assertTrue(skipped.text().startswith('⚠ '))
		self.assertIn(r'../x\n.txt', skipped.text())
		self.assertTrue(skipped.text().endswith(_SKIPPED.reason))
		self.assertFalse(skipped.flags() & Qt.ItemIsEnabled)
		self.assertFalse(skipped.flags() & Qt.ItemIsUserCheckable)
		self.assertIn(
			'1 rename · 1 move · 0 copies · 1 delete',
			[label.text() for label in dialog.findChildren(QLabel)],
		)

	def test_delete_preview_names_trash_outside_windows(self) -> None:
		with patch('core.describe_changes_dialog.is_windows', return_value=False):
			dialog = self._dialog()
		rows = dialog.findChild(QListWidget)
		self.assertEqual('delete  old.tmp > Trash', rows.item(2).text())

	def test_apply_returns_only_checked_steps_in_preview_order(self) -> None:
		def interact(dialog: DescribeChangesDialog) -> None:
			dialog.findChild(QListWidget).item(1).setCheckState(Qt.Unchecked)
			self._button(dialog, 'Apply').click()

		self.assertEqual(
			ApplyDescribedChanges((_RENAME, _DELETE)), self._show(interact)
		)

	def test_apply_is_disabled_until_an_accepted_row_is_checked(self) -> None:
		dialog = self._dialog()
		rows = dialog.findChild(QListWidget)
		apply_button = self._button(dialog, 'Apply')
		for index in range(len(_PLAN.steps)):
			rows.item(index).setCheckState(Qt.Unchecked)
		self.assertFalse(apply_button.isEnabled())
		rows.item(1).setCheckState(Qt.Checked)
		self.assertTrue(apply_button.isEnabled())

		dialog = self._dialog(ChangePlan((), (_SKIPPED,)))
		self.assertFalse(self._button(dialog, 'Apply').isEnabled())

	def test_refine_button_returns_text_even_without_accepted_steps(self) -> None:
		def interact(dialog: DescribeChangesDialog) -> None:
			refine_button = self._button(dialog, 'Refine')
			self.assertFalse(refine_button.isEnabled())
			field = dialog.findChild(QLineEdit)
			field.setText('   ')
			self.assertFalse(refine_button.isEnabled())
			field.setText('Use underscores instead')
			self.assertTrue(refine_button.isEnabled())
			refine_button.click()

		self.assertEqual(
			RefineDescribedChanges('Use underscores instead'),
			self._show(interact, ChangePlan((), (_SKIPPED,))),
		)

	def test_enter_in_refine_field_does_not_apply(self) -> None:
		def interact(dialog: DescribeChangesDialog) -> None:
			self.assertTrue(self._button(dialog, 'Apply').isEnabled())
			field = dialog.findChild(QLineEdit)
			field.setFocus()
			QTest.keyClick(field, Qt.Key_Return)
			self.assertTrue(dialog.isVisible())
			field.setText('Use underscores instead')
			QTest.keyClick(field, Qt.Key_Return)
			self.assertFalse(dialog.isVisible())

		self.assertEqual(
			RefineDescribedChanges('Use underscores instead'), self._show(interact)
		)

	def test_cancel_discards_selection_and_draft(self) -> None:
		def interact(dialog: DescribeChangesDialog) -> None:
			dialog.findChild(QLineEdit).setText('Unsent draft')
			self._button(dialog, 'Cancel').click()

		self.assertIsNone(self._show(interact))

	def test_ai_markup_is_displayed_literally(self) -> None:
		message = '<b>No changes</b> <a href="https://example.invalid">link</a>'
		dialog = self._dialog(ai_message=message)
		label, = [label for label in dialog.findChildren(QLabel)
		          if label.text() == message]
		self.assertEqual(Qt.PlainText, label.textFormat())

	def test_presenter_cleans_up_if_presentation_raises(self) -> None:
		with patch(
			'core.describe_changes_dialog.DescribeChangesDialog.exec_',
			side_effect=ValueError('presentation failed'),
		), patch.object(DescribeChangesDialog, 'deleteLater', autospec=True) as dispose:
			with self.assertRaisesRegex(ValueError, 'presentation failed'):
				show_describe_changes_dialog(_PLAN, None)
			dispose.assert_called_once()

	def _dialog(
		self, plan: ChangePlan = _PLAN, ai_message: str | None = None
	) -> DescribeChangesDialog:
		dialog = DescribeChangesDialog(plan, ai_message)
		self.addCleanup(dialog.deleteLater)
		return dialog

	def _show(
		self, interact: Callable[[DescribeChangesDialog], None],
		plan: ChangePlan = _PLAN,
	) -> ApplyDescribedChanges | RefineDescribedChanges | None:
		def execute(dialog: DescribeChangesDialog) -> int:
			dialog.show()
			try:
				interact(dialog)
				return dialog.result()
			finally:
				dialog.hide()

		with patch.object(DescribeChangesDialog, 'exec_', execute):
			return show_describe_changes_dialog(plan, None)

	def _button(self, dialog: DescribeChangesDialog, text: str) -> QPushButton:
		button, = [button for button in dialog.findChildren(QPushButton)
		           if button.text().replace('&', '') == text]
		return button
