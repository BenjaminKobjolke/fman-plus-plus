"""Entries shared by configured menus and their presentations."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Generic, TypeVar

MAX_MENU_DEPTH = 8
MAX_MENU_ENTRIES = 1024
SEPARATOR_CAPTION = '-'

# Flat entries keep the original (caption, shortcut, callback) representation.
MenuLeaf = tuple[str, str, Callable[[], None] | None]
MENU_SEPARATOR: MenuLeaf = (SEPARATOR_CAPTION, '', None)
_Leaf = TypeVar('_Leaf')


@dataclass(frozen=True)
class Submenu(Generic[_Leaf]):
	caption: str
	children: tuple[_Leaf | Submenu[_Leaf], ...]


MenuEntry = MenuLeaf | Submenu[MenuLeaf]


def walk_menu_entries(
	entries: Iterable[_Leaf | Submenu[_Leaf]], depth: int = 0
) -> Iterator[tuple[int, _Leaf | Submenu[_Leaf]]]:
	"""Visit each entry in display order, with depth zero at the root."""
	for entry in entries:
		yield depth, entry
		if isinstance(entry, Submenu):
			yield from walk_menu_entries(entry.children, depth + 1)
