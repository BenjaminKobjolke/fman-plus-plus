"""Move focus between buttons with the arrow keys."""

from typing import Callable

from PyQt5.QtCore import QEvent, QObject, Qt
from PyQt5.QtWidgets import QPushButton


ARROW_KEY_OFFSETS = {
	Qt.Key_Left: -1, Qt.Key_Up: -1, Qt.Key_Right: 1, Qt.Key_Down: 1
}


class ArrowKeyButtonFocus(QObject):
	def __init__(self, get_buttons: Callable[[], list[QPushButton]]):
		super().__init__()
		self._get_buttons = get_buttons
	def eventFilter(self, watched, event):
		# Qt only moves focus with Tab/Backtab, and MainWindow claims Tab for
		# switching panes (see its #focusNextPrevChild(...)). So move focus
		# between buttons with arrow keys instead.
		if event.type() != QEvent.KeyPress:
			return False
		offset = ARROW_KEY_OFFSETS.get(event.key())
		if offset is None:
			return False
		buttons = self._get_buttons()
		if len(buttons) < 2 or watched not in buttons:
			return False
		index = (buttons.index(watched) + offset) % len(buttons)
		buttons[index].setFocus(Qt.OtherFocusReason)
		return True
