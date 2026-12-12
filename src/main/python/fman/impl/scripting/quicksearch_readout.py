"""Typed, read-only snapshots of the visible Quicksearch result model."""

from dataclasses import dataclass
from typing import Optional, Tuple

from PyQt5.QtWidgets import QListView

from fman.impl.quicksearch import ItemRole, Quicksearch


@dataclass(frozen=True)
class QuicksearchRowReadout:
	title: str
	hint: str
	description: str


@dataclass(frozen=True)
class QuicksearchListReadout:
	items: Tuple[QuicksearchRowReadout, ...]
	current_index: Optional[int]


def quicksearch_list_readout(dialog: Quicksearch) -> QuicksearchListReadout:
	view = dialog.findChild(QListView)
	if view is None:
		return QuicksearchListReadout((), None)

	model = view.model()
	items = tuple(
		QuicksearchRowReadout(
			title=str(item.title),
			hint=str(item.hint),
			description=str(item.description),
		)
		for row in range(model.rowCount(view.rootIndex()))
		for item in (model.data(model.index(row, 0, view.rootIndex()), ItemRole),)
		if item is not None
	)
	index = view.currentIndex()
	current_index = index.row() if index.isValid() else None
	if current_index is not None and not 0 <= current_index < len(items):
		current_index = None
	return QuicksearchListReadout(items, current_index)
