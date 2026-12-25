"""Turn fman's configured menu entries into a request for the helper."""

from dataclasses import dataclass
from fman.impl.system_context_menu.models import MenuEntry, MenuRequest, \
	MenuSource, Modifiers, SEPARATOR_CAPTION
from fman.impl.system_context_menu.targets import resolve_target
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QContextMenuEvent, QScreen
from typing import Callable, Iterable, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
	from fman.impl.view import FileListView

# Caption, shortcut and callback, as ContextMenuProvider supplies them.
ProviderEntry = Tuple[str, str, Optional[Callable[[], None]]]

@dataclass(frozen=True)
class MenuPresentation:
	entries: Tuple[ProviderEntry, ...]
	# None when only fman's ordinary menu can show the entries.
	request: Optional[MenuRequest]

	def callback_for(self, action_id: int) -> Callable[[], None]:
		"""Raises KeyError for an ID that this menu did not hand out."""
		return {
			id_: callback for id_, (caption, _, callback)
			in _number(self.entries) if caption != SEPARATOR_CAPTION
		}[action_id]

def capture_source(
	view: 'FileListView', event: QContextMenuEvent, clicked: Optional[str],
	y_offset: int
) -> MenuSource:
	"""Call this after the view adjusted its selection to the click."""
	modifiers = Modifiers.NONE
	if event.modifiers() & Qt.ShiftModifier:
		modifiers |= Modifiers.SHIFT
	if event.modifiers() & Qt.ControlModifier:
		modifiers |= Modifiers.CONTROL
	return MenuSource(
		directory=view.model().get_location(),
		selected=tuple(view.get_selected_files()),
		clicked=clicked,
		cursor=view.get_file_under_cursor(),
		by_keyboard=event.reason() == QContextMenuEvent.Keyboard,
		position=to_physical(
			event.globalPos() + QPoint(0, y_offset), view.screen()
		),
		modifiers=modifiers
	)

def to_physical(position: QPoint, screen: QScreen) -> Tuple[int, int]:
	"""Undo Qt's scaling, which keeps each screen's top left corner in place."""
	origin = screen.geometry().topLeft()
	physical = origin + (position - origin) * screen.devicePixelRatio()
	return physical.x(), physical.y()

def create_presentation(
	entries: Iterable[ProviderEntry], source: MenuSource
) -> MenuPresentation:
	entries = tuple(entries)
	target = resolve_target(source) if entries else None
	if target is None:
		return MenuPresentation(entries, None)
	menu_entries = tuple(
		MenuEntry(
			caption, shortcut, None if caption == SEPARATOR_CAPTION else id_
		)
		for id_, (caption, shortcut, _) in _number(entries)
	)
	return MenuPresentation(entries, MenuRequest(
		target, menu_entries, source.position, source.modifiers
	))

def _number(entries: Tuple[ProviderEntry, ...]):
	# From 1 because native menus report 0 for "cancelled".
	return enumerate(entries, 1)
