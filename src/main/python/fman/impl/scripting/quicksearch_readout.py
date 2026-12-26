"""Typed, read-only snapshots of Quicksearch results and progress."""

from dataclasses import dataclass
from typing import Optional, Tuple

from PyQt5.QtWidgets import QLabel, QListView, QProgressBar, QWidget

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


@dataclass(frozen=True)
class QuicksearchProgressReadout:
	busy: bool
	text: str


def quicksearch_progress_readout(
	dialog: Quicksearch,
) -> Optional[QuicksearchProgressReadout]:
	"""Read the rendered progress widgets on the GUI thread."""
	row = dialog.findChild(QWidget, 'progress-container')
	if row is None or not row.isVisible():
		return None
	bar = row.findChild(QProgressBar, 'progress')
	if bar is None:
		return None
	busy = bar.isVisible()
	label = row.findChild(QLabel, 'progress-label')
	if label is not None and label.isVisible():
		return QuicksearchProgressReadout(busy=busy, text=label.text())
	if busy:
		return QuicksearchProgressReadout(busy=True, text='')
	return None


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
