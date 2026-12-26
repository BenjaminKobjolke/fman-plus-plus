"""Read and validate the active fman file-view menu on the Qt thread."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import cast
from uuid import uuid4

from PyQt5 import sip
from PyQt5.QtWidgets import QAction, QApplication, QMenu, QWidget

from fman.impl.view import Menu
from fman.impl.view.context_menu_actions import (
	FileMenuSource, action_caption, activate_action, popup_chain,
)

_NO_MENU = 'No fman file-view context menu is open.'
_STALE_MENU = 'The context menu snapshot is stale. Read the menu again.'
_NATIVE_MENU = 'The Windows context menu is unsupported.'


class ContextMenuUnavailable(Exception):
	"""The requested menu or action cannot safely be used."""


@dataclass(frozen=True)
class ContextMenuLeaf:
	action_id: str
	caption: str
	path: tuple[str, ...]
	enabled: bool
	visible: bool


@dataclass(frozen=True)
class ContextMenuSnapshot:
	menu_id: str
	actions: tuple[ContextMenuLeaf, ...]


@dataclass(frozen=True)
class _MenuItem:
	menu: QMenu
	action: QAction
	submenu: QMenu | None
	text: str
	path: tuple[str, ...]
	separator: bool
	enabled: bool
	visible: bool

	@property
	def is_leaf(self) -> bool:
		return self.submenu is None and not self.separator


@dataclass(frozen=True)
class _OpenMenu:
	source: FileMenuSource
	chain: tuple[QMenu, ...]
	items: tuple[_MenuItem, ...]


@dataclass(frozen=True)
class _MenuRead:
	menu_id: str
	menu: _OpenMenu
	leaves: dict[str, _MenuItem]


class ContextMenuController:
	"""Hold identifiers for the last inspection in one automation instance."""

	def __init__(self, window: QWidget) -> None:
		self._window = window
		self._latest: _MenuRead | None = None

	def inspect(self) -> ContextMenuSnapshot:
		self._latest = None
		menu = self._open_menu()
		leaves = {uuid4().hex: item for item in menu.items if item.is_leaf}
		latest = _MenuRead(uuid4().hex, menu, leaves)
		self._latest = latest
		return ContextMenuSnapshot(latest.menu_id, tuple(
			ContextMenuLeaf(action_id, item.path[-1], item.path,
				item.enabled, item.visible)
			for action_id, item in leaves.items()
		))

	def choose(self, menu_id: str, action_id: str) -> None:
		latest = self._latest
		if latest is None or latest.menu_id != menu_id:
			raise ContextMenuUnavailable(_STALE_MENU)
		try:
			if latest.menu != self._open_menu():
				raise ContextMenuUnavailable(_STALE_MENU)
		except ContextMenuUnavailable:
			self._latest = None
			raise
		item = latest.leaves.get(action_id)
		if item is None:
			raise ContextMenuUnavailable('The context menu action is unknown.')
		if not item.visible or not item.enabled:
			raise ContextMenuUnavailable(
				'The context menu action is hidden or disabled.'
			)
		if sum(leaf.path == item.path for leaf in latest.leaves.values()) != 1:
			raise ContextMenuUnavailable('The context menu action path is ambiguous.')
		# Invalidate the IDs before close signals or the callback can reenter.
		self._latest = None
		menu = latest.menu
		activate_action(menu.chain, item.action, lambda: self._confirm_source(menu))

	def _confirm_source(self, menu: _OpenMenu) -> None:
		from fman.impl.system_context_menu.input_guard import InputGuard

		# Closing Qt menus emits signals synchronously. Those callbacks can
		# change the source or the actions before we get to QAction.trigger().
		root, source = cast(Menu, menu.chain[-1]), menu.source
		if (
			InputGuard.is_active() or QApplication.activeModalWidget()
			or QApplication.activePopupWidget()
			or not self._owns_source(root, source) or root.file_source is not source
			or source != FileMenuSource.capture(source.view)
			or not self._uses_source_selection(source)
			or menu.items != tuple(_read_items(root))
		):
			raise ContextMenuUnavailable(_STALE_MENU)

	def _open_menu(self) -> _OpenMenu:
		from fman.impl.system_context_menu.input_guard import InputGuard

		if InputGuard.is_active():
			raise ContextMenuUnavailable(_NATIVE_MENU)
		popup = QApplication.activePopupWidget()
		if not isinstance(popup, QMenu) or QApplication.activeModalWidget():
			raise ContextMenuUnavailable(_NO_MENU)
		chain = popup_chain(popup)
		root = chain[-1]
		if not isinstance(root, Menu) or not all(menu.isVisible() for menu in chain):
			raise ContextMenuUnavailable(_NO_MENU)
		source = root.file_source
		if source is None or not self._owns_source(root, source):
			raise ContextMenuUnavailable(_NO_MENU)
		if source != FileMenuSource.capture(source.view):
			raise ContextMenuUnavailable(_STALE_MENU)
		if not self._uses_source_selection(source):
			raise ContextMenuUnavailable(_NO_MENU)
		return _OpenMenu(source, chain, tuple(_read_items(root)))

	@staticmethod
	def _uses_source_selection(source: FileMenuSource) -> bool:
		# Compact and thumbnail views can share this selection with their table.
		return (
			source.visible
			and source.command_view.selectionModel() is source.view.selectionModel()
		)

	def _owns_source(self, root: Menu, source: FileMenuSource) -> bool:
		view = source.view
		return (
			not sip.isdeleted(root) and not sip.isdeleted(view)
			and root.parentWidget() is view
			and view.window() is self._window
		)


def _read_items(menu: QMenu, parent: _MenuItem | None = None) -> Iterator[_MenuItem]:
	for action in menu.actions():
		text = action.text()
		caption = action_caption(text)
		path = (caption,) if parent is None else (*parent.path, caption)
		submenu = action.menu()
		item = _MenuItem(
			menu, action, submenu, text, path, action.isSeparator(),
			action.isEnabled() and (parent is None or parent.enabled),
			action.isVisible() and (parent is None or parent.visible),
		)
		yield item
		if submenu is not None and submenu.parentWidget() is menu:
			yield from _read_items(submenu, item)
