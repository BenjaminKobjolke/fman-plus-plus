"""The overwrite prompt uses a QDialog to arrange its buttons in four rows."""
from dataclasses import dataclass
from enum import Enum
from fman.impl.dialog_title import DialogTitle
from fman.impl.wrapped_label import WrappedLabel
from fbs_runtime.platform import is_mac
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, \
	QPushButton, QVBoxLayout


EXISTING_LABEL = 'Existing'
INCOMING_LABEL = 'Incoming'
SIZE_LABEL = 'Size'
MODIFIED_LABEL = 'Modified'
VERSION_LABEL = 'Version'
NEWER_MARK = ' (newer)'
LARGER_MARK = ' (larger)'
BUTTON_LABELS = {
	'OVERWRITE': '&Overwrite',
	'OVERWRITE_ALL': 'Overwrite &all',
	'RENAME': '&Rename',
	'KEEP_BOTH': 'Keep &both',
	'KEEP_BOTH_ALL': 'Keep both &all',
	'SKIP': '&Skip',
	'SKIP_ALL': 'S&kip all',
	'ABORT': 'A&bort',
}


class OverwriteChoice(Enum):
	OVERWRITE = 'overwrite'
	OVERWRITE_ALL = 'overwrite_all'
	RENAME = 'rename'
	KEEP_BOTH = 'keep_both'
	KEEP_BOTH_ALL = 'keep_both_all'
	SKIP = 'skip'
	SKIP_ALL = 'skip_all'
	ABORT = 'abort'


BUTTON_ROWS = (
	(OverwriteChoice.OVERWRITE, OverwriteChoice.OVERWRITE_ALL),
	(OverwriteChoice.RENAME, OverwriteChoice.KEEP_BOTH),
	(OverwriteChoice.KEEP_BOTH_ALL, OverwriteChoice.SKIP_ALL),
	(OverwriteChoice.SKIP, OverwriteChoice.ABORT),
)
ARROW_KEYS = (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down)


@dataclass(frozen=True)
class FileDetails:
	size: str
	modified: str
	version: str = ''
	is_larger: bool = False
	is_newer: bool = False


class OverwriteDialog(QDialog):
	def __init__(self, parent, text, details):
		super().__init__(parent)
		self.choice = OverwriteChoice.ABORT
		self.buttons = {}
		self.button_rows = []
		self._button_grid = []
		self.setWindowTitle('File already exists')

		layout = QVBoxLayout(self)
		layout.addWidget(DialogTitle(self.windowTitle(), self))
		message = WrappedLabel(str(text), self)
		message.setObjectName('title')
		layout.addWidget(message)
		if details is not None:
			self._add_details(layout, details)

		for choices in BUTTON_ROWS:
			row = QHBoxLayout()
			self.button_rows.append(row)
			button_row = []
			self._button_grid.append(button_row)
			row.addStretch()
			for choice in choices:
				button = QPushButton(BUTTON_LABELS[choice.name], self)
				button.setObjectName(choice.name.lower())
				button.installEventFilter(self)
				button.clicked.connect(
					lambda _checked=False, selected=choice: self._choose(selected)
				)
				self.buttons[choice] = button
				button_row.append(button)
				row.addWidget(button)
			row.addStretch()
			layout.addLayout(row)

		self.buttons[OverwriteChoice.OVERWRITE].setDefault(True)
		# exec_in_window focuses the dialog; the arrow-key filter needs button focus.
		self.setFocusProxy(self.buttons[OverwriteChoice.OVERWRITE])
		self.buttons[OverwriteChoice.OVERWRITE].setFocus(Qt.OtherFocusReason)

	def eventFilter(self, watched, event):
		if (
			event.type() == QEvent.KeyPress
			and event.key() in ARROW_KEYS
			and watched in self.buttons.values()
		):
			# Qt arrow navigation uses the main window focus chain, which
			# fman disables for Tab.
			self._neighbour(watched, event.key()).setFocus(Qt.OtherFocusReason)
			return True
		return super().eventFilter(watched, event)

	def _neighbour(self, button, key):
		for row_index, row in enumerate(self._button_grid):
			if button in row:
				column_index = row.index(button)
				break

		if key in (Qt.Key_Left, Qt.Key_Right):
			buttons = [button for row in self._button_grid for button in row]
			step = 1 if key == Qt.Key_Right else -1
			return buttons[(buttons.index(button) + step) % len(buttons)]

		step = 1 if key == Qt.Key_Down else -1
		target_row = self._button_grid[(row_index + step) % len(self._button_grid)]
		return target_row[min(column_index, len(target_row) - 1)]

	def _add_details(self, layout, details):
		existing, incoming = details
		grid = QGridLayout()
		grid.addWidget(QLabel(''), 0, 0)
		grid.addWidget(QLabel(EXISTING_LABEL), 0, 1)
		grid.addWidget(QLabel(INCOMING_LABEL), 0, 2)
		rows = (
			(SIZE_LABEL, 'size', LARGER_MARK, 'is_larger'),
			(MODIFIED_LABEL, 'modified', NEWER_MARK, 'is_newer'),
		)
		if existing.version or incoming.version:
			rows += ((VERSION_LABEL, 'version', '', ''),)
		for row_index, (label, attribute, mark, mark_attribute) in enumerate(
			rows, start=1
		):
			grid.addWidget(QLabel(label), row_index, 0)
			for column, detail in enumerate((existing, incoming), start=1):
				value = getattr(detail, attribute)
				if mark_attribute and getattr(detail, mark_attribute):
					value += mark
				grid.addWidget(QLabel(value), row_index, column)
		layout.addLayout(grid)

	def _choose(self, choice):
		self.choice = choice
		self.accept()

	def keyPressEvent(self, event):
		if not self._press_mnemonic(event):
			super().keyPressEvent(event)

	def _press_mnemonic(self, event):
		# Qt has no mnemonics on macOS, yet the theme underlines them. As in
		# MessageBox, Cmd+letter (Qt's Control) stands in for Alt+letter:
		# a letter of one button presses it, a letter several share moves
		# the focus among them, as mnemonics do on Windows.
		if not is_mac() or event.modifiers() != Qt.ControlModifier:
			return False
		key = event.key()
		if not Qt.Key_A <= key <= Qt.Key_Z:
			return False
		letter = chr(key).lower()
		matches = [
			button for row in self._button_grid for button in row
			if _mnemonic(button.text()) == letter
		]
		if not matches:
			return False
		if len(matches) == 1:
			matches[0].click()
		else:
			focused = self.focusWidget()
			index = matches.index(focused) + 1 if focused in matches else 0
			matches[index % len(matches)].setFocus(Qt.ShortcutFocusReason)
		return True

	def reject(self):
		self.choice = OverwriteChoice.ABORT
		super().reject()


def _mnemonic(label):
	index = label.find('&')
	return label[index + 1].lower() if 0 <= index < len(label) - 1 else ''
