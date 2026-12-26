"""Find and activate Qt actions while a context menu still owns its selection."""

from collections.abc import Callable
from dataclasses import dataclass
import re
from typing import TYPE_CHECKING

from PyQt5 import sip
from PyQt5.QtCore import QAbstractItemModel
from PyQt5.QtWidgets import QAbstractItemView, QAction, QApplication, QMenu

if TYPE_CHECKING:
	from fman.impl.view import FileListView


@dataclass(frozen=True)
class FileMenuSource:
	"""The file view and target state used to build a context menu."""

	view: 'FileListView'
	command_view: QAbstractItemView
	model: QAbstractItemModel
	location: str
	selection: frozenset[str]
	cursor: str | None
	visible: bool

	@classmethod
	def capture(cls, view: 'FileListView') -> 'FileMenuSource':
		command_view = view.get_command_view()
		model = view.model()
		return cls(
			view, command_view, model, model.get_location(),
			frozenset(view.get_selected_files()), view.get_file_under_cursor(),
			command_view.isVisible(),
		)


def action_caption(text: str) -> str:
	"""Strip mnemonic markers while keeping escaped literal ampersands."""
	return re.sub(r'&(.)', r'\1', text)


def find_captioned_action(caption: str) -> tuple[QMenu, QAction]:
	menu = QApplication.activePopupWidget()
	if not isinstance(menu, QMenu):
		raise ValueError(
			f'Cannot choose context menu action {caption!r}: no menu is open.'
		)
	matches = [
		action for action in menu.actions() if action_caption(action.text()) == caption
	]
	if len(matches) != 1:
		raise ValueError(
			f'Expected one context menu action {caption!r}; found {len(matches)}.'
		)
	return menu, matches[0]


def popup_chain(menu: QMenu) -> tuple[QMenu, ...]:
	"""Return a popup and its attached menu ancestors, child first."""
	chain = [menu]
	while isinstance(parent := menu.parentWidget(), QMenu):
		if menu.menuAction() not in parent.actions():
			break
		chain.append(parent)
		menu = parent
	return tuple(chain)


def activate_action(
	chain: tuple[QMenu, ...], action: QAction,
	confirm: Callable[[], None] | None = None,
) -> None:
	# Closing exits the nested Qt loop once this call returns. Triggering here
	# still lets the command see any temporary right-click selection.
	for menu in chain:
		if not sip.isdeleted(menu):
			menu.close()
	if confirm is not None:
		confirm()
	action.trigger()
