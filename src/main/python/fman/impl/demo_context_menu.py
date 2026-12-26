"""Navigate an active Qt context menu during a recording."""

from dataclasses import dataclass

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtWidgets import QApplication

from fman.impl.view.context_menu_actions import (
	activate_action, find_captioned_action, popup_chain,
)


@dataclass(frozen=True)
class OpenContextMenuSubmenu:
	"""Open the child menu whose parent action has the given caption."""

	text: str


def open_context_menu_submenu(caption: str) -> None:
	menu, action = find_captioned_action(caption)
	submenu = action.menu()
	if submenu is None:
		raise ValueError(f'Context menu action {caption!r} has no submenu.')
	if not action.isEnabled():
		raise ValueError(f'Context menu action {caption!r} is disabled.')
	# Let Qt position the child and associate it with the open parent popup.
	menu.setActiveAction(action)
	direction = Qt.Key_Left if menu.isRightToLeft() else Qt.Key_Right
	event = QKeyEvent(QEvent.KeyPress, direction, Qt.NoModifier)
	QApplication.sendEvent(menu, event)
	if not submenu.isVisible():
		raise ValueError(f'Context menu action {caption!r} did not open its submenu.')


def choose_context_menu_action(caption: str) -> None:
	menu, action = find_captioned_action(caption)
	activate_action(popup_chain(menu), action)
