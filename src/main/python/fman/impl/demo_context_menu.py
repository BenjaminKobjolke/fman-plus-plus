"""Navigate an active Qt context menu during a recording."""

from dataclasses import dataclass
import re

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QKeyEvent
from PyQt5.QtWidgets import QAction, QApplication, QMenu


@dataclass(frozen=True)
class OpenContextMenuSubmenu:
	"""Open the child menu whose parent action has the given caption."""

	text: str


def open_context_menu_submenu(caption: str) -> None:
	menu, action = _find_action(caption)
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
	menu, action = _find_action(caption)
	while True:
		parent = menu.parentWidget()
		if not isinstance(parent, QMenu) or menu.menuAction() not in parent.actions():
			menu.close()
			break
		menu.close()
		menu = parent
	action.trigger()


def _find_action(caption: str) -> tuple[QMenu, QAction]:
	menu = QApplication.activePopupWidget()
	if not isinstance(menu, QMenu):
		raise ValueError(
			f'Cannot choose context menu action {caption!r}: no menu is open.'
		)
	actions = [
		action for action in menu.actions()
		if re.sub(r'&(.)', r'\1', action.text()) == caption
	]
	if len(actions) != 1:
		raise ValueError(
			f'Expected one context menu action {caption!r}; found {len(actions)}.'
		)
	return menu, actions[0]
