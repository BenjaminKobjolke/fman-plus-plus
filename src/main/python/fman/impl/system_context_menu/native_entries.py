"""Build the configured part of a Windows context menu."""

from fman.impl.context_menu_entries import SEPARATOR_CAPTION, Submenu
from fman.impl.system_context_menu.models import MenuEntry, NativeMenuEntry
from itertools import count
from PyQt5.QtGui import QKeySequence
from typing import Iterator

import win32con
import win32gui


def append_fman_entries(
	menu: int, entries: tuple[NativeMenuEntry, ...], first_action_id: int
) -> dict[int, int]:
	actions: dict[int, int] = {}
	_append_entries(menu, entries, count(first_action_id), actions)
	return actions


def _append_entries(
	menu: int, entries: tuple[NativeMenuEntry, ...], native_ids: Iterator[int],
	actions: dict[int, int]
) -> None:
	has_entries = needs_separator = False
	for entry in entries:
		if entry.caption == SEPARATOR_CAPTION:
			needs_separator = has_entries
			continue
		if needs_separator:
			win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, '')
			needs_separator = False
		if isinstance(entry, Submenu):
			popup = append_popup(menu, entry.caption)
			_append_entries(popup, entry.children, native_ids, actions)
		elif entry.action_id is not None:
			native_id = next(native_ids)
			win32gui.AppendMenu(menu, win32con.MF_STRING, native_id, _label(entry))
			actions[native_id] = entry.action_id
		has_entries = True


def append_popup(parent: int, caption: str) -> int:
	"""Transfer the new popup to the parent once it has been attached."""
	popup = win32gui.CreatePopupMenu()
	try:
		win32gui.AppendMenu(parent, win32con.MF_POPUP, popup, caption)
	except BaseException:
		win32gui.DestroyMenu(popup)
		raise
	return popup


def contains_popup(menu: int, handle: int) -> bool:
	"""Look up a live popup, including descendants created lazily by the shell."""
	if same_menu(menu, handle):
		return True
	for index in range(win32gui.GetMenuItemCount(menu)):
		child = win32gui.GetSubMenu(menu, index)
		if child and contains_popup(child, handle):
			return True
	return False


def same_menu(handle: int, other: int) -> bool:
	# Only these bits count, and the others depend on who passed the handle.
	return (handle ^ other) & 0xFFFFFFFF == 0


def _label(entry: MenuEntry) -> str:
	# Through Qt, to spell the keys like fman's ordinary menu.
	shortcut = QKeySequence(entry.shortcut).toString(QKeySequence.NativeText)
	return entry.caption + ('\t' + shortcut if shortcut else '')
