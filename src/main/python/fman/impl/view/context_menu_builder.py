"""Populate a Qt context menu with configured groups and submenus."""

from collections.abc import Iterable
from fman.impl.context_menu_entries import SEPARATOR_CAPTION, MenuEntry, \
	Submenu, walk_menu_entries
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QMenu


def populate_context_menu(menu: QMenu, entries: Iterable[MenuEntry]) -> None:
	menus = [menu]
	for depth, entry in walk_menu_entries(entries):
		parent = menus[depth]
		if isinstance(entry, Submenu):
			submenu = type(parent)(entry.caption, parent)
			parent.addMenu(submenu)
			menus[depth + 1:] = [submenu]
			continue
		caption, shortcut, callback = entry
		if caption == SEPARATOR_CAPTION:
			parent.addSeparator()
		else:
			action = parent.addAction(caption)
			action.triggered.connect(lambda _, run=callback: run())
			if shortcut:
				action.setShortcut(QKeySequence(shortcut))
