"""Palette commands that give the chosen folders a name color or remove it.

The colors are stored by core/folder_colors.py and painted through the same
pane colorer as file coloring (core/file_colors.py).
"""
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager

from core.color_label_operations import apply_moves
from core.color_label_results import MoveResult, snapshot_labels
from core.file_colors import apply
from core.folder_colors import COLOR_TOKENS, NO_COLOR, set_colors
from core.quicksearch_matchers import contains_chars, \
	contains_chars_after_separator, matched_in_order
from fman import (
	DirectoryPane, DirectoryPaneCommand, QuicksearchItem, show_quicksearch,
	show_status_message
)
from fman.fs import is_dir


__all__ = ['ClearFolderColor', 'SetFolderColor']

NO_FOLDER_MESSAGE = 'No folder selected.'
_MATCHERS = (contains_chars_after_separator(' '), contains_chars)


def get_color_items(query: str) -> list[QuicksearchItem]:
	names = list(COLOR_TOKENS) + [NO_COLOR]
	return matched_in_order(
		_MATCHERS, [(name, name) for name in names], query,
		lambda value, text, highlight: QuicksearchItem(value, text, highlight)
	)


def choose_color() -> str | None:
	"""Return a color name or NO_COLOR. Cancellation returns None."""
	result = show_quicksearch(get_color_items)
	return result[1] if result else None


def apply_item_color(
	pane: DirectoryPane, urls: Sequence[str], name: str | None
) -> None:
	set_colors(urls, name)
	refresh_pane_colors(pane)


@contextmanager
def follow_move_colors(
	pane: DirectoryPane, urls: Sequence[str],
	completed_moves: Callable[[], tuple[MoveResult, ...]]
) -> Iterator[None]:
	snapshot = snapshot_labels(urls)
	try:
		yield
	finally:
		if apply_moves(snapshot, completed_moves()):
			refresh_pane_colors(pane)


def refresh_pane_colors(pane: DirectoryPane) -> None:
	for open_pane in pane.window.get_panes():
		apply(open_pane)


class _FolderColorCommand(DirectoryPaneCommand):
	def _chosen_folders(self):
		folders = [url for url in self.get_chosen_files() if is_dir(url)]
		if not folders:
			show_status_message(NO_FOLDER_MESSAGE, timeout_secs=3)
		return folders

	def _store(self, folders, name):
		apply_item_color(self.pane, folders, name)


class SetFolderColor(_FolderColorCommand):
	aliases = ('Set folder colour',)

	def __call__(self):
		folders = self._chosen_folders()
		if not folders:
			return
		color = choose_color()
		if color is not None:
			self._store(folders, None if color == NO_COLOR else color)


class ClearFolderColor(_FolderColorCommand):
	aliases = ('Clear folder colour',)

	def __call__(self):
		folders = self._chosen_folders()
		if folders:
			self._store(folders, None)
