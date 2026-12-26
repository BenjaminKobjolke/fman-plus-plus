"""Preview proposed file changes and collect the user's decision."""
from collections import Counter
from dataclasses import dataclass

from PyQt5 import sip
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
	QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit,
	QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from core.change_planner import ChangePlan, PlannedChange
from core.described_changes import ChangeOperation, ChangeOperationType
from fman.impl.util.os_ import is_windows
from fman.impl.util.qt.thread import run_in_main_thread


_COUNT_LABELS = (
	(ChangeOperationType.RENAME, 'rename', 'renames'),
	(ChangeOperationType.MOVE, 'move', 'moves'),
	(ChangeOperationType.COPY, 'copy', 'copies'),
	(ChangeOperationType.DELETE, 'delete', 'deletes'),
)


@dataclass(frozen=True)
class ApplyDescribedChanges:
	"""Apply the checked steps in their preview order."""

	steps: tuple[PlannedChange, ...]


@dataclass(frozen=True)
class RefineDescribedChanges:
	"""Ask for an updated plan using this message."""

	message: str


@run_in_main_thread
def show_describe_changes_dialog(
	plan: ChangePlan, ai_message: str | None
) -> ApplyDescribedChanges | RefineDescribedChanges | None:
	"""Present the preview on Qt's thread and return the user's decision."""
	dialog = DescribeChangesDialog(plan, ai_message)
	try:
		if dialog.exec_() == QDialog.Accepted:
			return dialog.decision
		return None
	finally:
		if not sip.isdeleted(dialog):
			dialog.deleteLater()


class DescribeChangesDialog(QDialog):
	"""A checklist for accepted and skipped proposals and a refinement field."""

	def __init__(self, plan: ChangePlan, ai_message: str | None) -> None:
		parent = QApplication.activeWindow()
		while isinstance(parent, QDialog):
			parent = parent.parentWidget()
		super().__init__(parent)
		self.decision: ApplyDescribedChanges | RefineDescribedChanges | None = None
		self.setWindowTitle('Describe changes')
		self.resize(600, 400)
		self._steps = plan.steps
		layout = QVBoxLayout(self)
		layout.addWidget(QLabel(_status_text(plan.steps), self))
		if ai_message:
			message = QLabel(self)
			message.setTextFormat(Qt.PlainText)
			message.setWordWrap(True)
			message.setText(ai_message)
			layout.addWidget(message)

		self._rows = QListWidget(self)
		self._rows.setAccessibleName('Proposed file changes')
		for step in plan.steps:
			text = format_change_operation(step.operation)
			row = QListWidgetItem(text, self._rows)
			row.setFlags(
				Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
			)
			row.setCheckState(Qt.Checked)
		for skipped in plan.skipped:
			text = format_change_operation(skipped.operation)
			row = QListWidgetItem(f'⚠ {text} — {skipped.reason}', self._rows)
			row.setFlags(Qt.NoItemFlags)
		layout.addWidget(self._rows)

		refine_row = QHBoxLayout()
		self._refine_field = QLineEdit(self)
		self._refine_field.setAccessibleName('Refine changes')
		self._refine_field.setPlaceholderText('Describe a refinement')
		self._refine_field.returnPressed.connect(self._refine)
		refine_row.addWidget(self._refine_field)
		self._refine_button = QPushButton('Refine', self)
		self._refine_button.setAutoDefault(False)
		self._refine_button.setEnabled(False)
		self._refine_button.clicked.connect(self._refine)
		self._refine_field.textChanged.connect(self._update_refine)
		refine_row.addWidget(self._refine_button)
		layout.addLayout(refine_row)

		buttons = QDialogButtonBox(
			QDialogButtonBox.Apply | QDialogButtonBox.Cancel, parent=self
		)
		for button in buttons.buttons():
			button.setAutoDefault(False)
		self._apply_button = buttons.button(QDialogButtonBox.Apply)
		self._apply_button.clicked.connect(self._apply)
		buttons.rejected.connect(self.reject)
		self._rows.itemChanged.connect(self._update_apply)
		self._update_apply()
		layout.addWidget(buttons)

	def _checked_steps(self) -> tuple[PlannedChange, ...]:
		return tuple(
			step for index, step in enumerate(self._steps)
			if self._rows.item(index).checkState() == Qt.Checked
		)

	def _update_apply(self) -> None:
		self._apply_button.setEnabled(bool(self._checked_steps()))

	def _update_refine(self, message: str) -> None:
		self._refine_button.setEnabled(bool(message.strip()))

	def _apply(self) -> None:
		steps = self._checked_steps()
		if steps:
			self.decision = ApplyDescribedChanges(steps)
			self.accept()

	def _refine(self) -> None:
		message = self._refine_field.text().strip()
		if message:
			self.decision = RefineDescribedChanges(message)
			self.accept()


def _status_text(steps: tuple[PlannedChange, ...]) -> str:
	counts = Counter(step.operation.type for step in steps)
	return ' · '.join(
		f'{counts[kind]} {single if counts[kind] == 1 else plural}'
		for kind, single, plural in _COUNT_LABELS
	)


def format_change_operation(operation: ChangeOperation) -> str:
	"""Describe an operation using the names shown to the user."""
	source = _visible_name(operation.source)
	if operation.type is ChangeOperationType.DELETE:
		target = 'Recycle Bin' if is_windows() else 'Trash'
	else:
		target = _visible_name(operation.target or '')
		if operation.other_pane:
			target = f'other pane: {target}'
	return f'{operation.type.value}  {source} > {target}'


def _visible_name(name: str) -> str:
	# Keep control characters and line breaks from changing the preview layout.
	return ''.join(char if char.isprintable() else repr(char)[1:-1] for char in name)
