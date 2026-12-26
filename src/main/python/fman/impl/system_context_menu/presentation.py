"""Turn fman's configured menu entries into a request for the helper."""

from dataclasses import dataclass, field
from fman.impl.context_menu_entries import MenuEntry as ProviderEntry, Submenu
from fman.impl.system_context_menu.models import MenuEntry, MenuRequest, \
	MenuSource, Modifiers, NativeMenuEntry
from fman.impl.system_context_menu.targets import resolve_target
from itertools import count
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QContextMenuEvent, QScreen
from typing import Callable, Iterable, Iterator, Optional, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
	from fman.impl.view import FileListView

@dataclass(frozen=True)
class MenuPresentation:
	entries: Tuple[ProviderEntry, ...]
	# None when only fman's ordinary menu can show the entries.
	request: Optional[MenuRequest]
	_callbacks: dict[int, Callable[[], None]] = field(
		default_factory=dict, repr=False, compare=False
	)

	def callback_for(self, action_id: int) -> Callable[[], None]:
		"""Raises KeyError for an ID that this menu did not hand out."""
		return self._callbacks[action_id]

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
	callbacks: dict[int, Callable[[], None]] = {}
	menu_entries = _number_entries(entries, count(1), callbacks)
	return MenuPresentation(
		entries, MenuRequest(target, menu_entries, source.position, source.modifiers),
		callbacks
	)

def _number_entries(
	entries: tuple[ProviderEntry, ...], ids: Iterator[int],
	callbacks: dict[int, Callable[[], None]]
) -> tuple[NativeMenuEntry, ...]:
	result: list[NativeMenuEntry] = []
	for entry in entries:
		# Count separators and branches too, preserving IDs in flat menus.
		action_id = next(ids)
		if isinstance(entry, Submenu):
			children = _number_entries(entry.children, ids, callbacks)
			result.append(Submenu(entry.caption, children))
		else:
			caption, shortcut, callback = entry
			if callback is not None:
				callbacks[action_id] = callback
			result.append(MenuEntry(
				caption, shortcut, action_id if callback is not None else None
			))
	return tuple(result)
