"""Palette commands that give the chosen folders a name color or remove it.

The colors are stored by core/folder_colors.py and painted through the same
pane colorer as file coloring (core/file_colors.py).
"""
from core.file_colors import apply
from core.folder_colors import COLOR_TOKENS, NO_COLOR, set_colors
from core.quicksearch_matchers import contains_chars, \
	contains_chars_after_separator, matched_in_order
from fman import DirectoryPaneCommand, QuicksearchItem, show_quicksearch, \
	show_status_message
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


class _FolderColorCommand(DirectoryPaneCommand):
	def _chosen_folders(self):
		folders = [url for url in self.get_chosen_files() if is_dir(url)]
		if not folders:
			show_status_message(NO_FOLDER_MESSAGE, timeout_secs=3)
		return folders

	def _store(self, folders, name):
		set_colors(folders, name)
		for pane in self.pane.window.get_panes():
			apply(pane)


class SetFolderColor(_FolderColorCommand):
	aliases = ('Set folder colour',)

	def __call__(self):
		folders = self._chosen_folders()
		if not folders:
			return
		result = show_quicksearch(get_color_items)
		if result:
			self._store(folders, None if result[1] == NO_COLOR else result[1])


class ClearFolderColor(_FolderColorCommand):
	aliases = ('Clear folder colour',)

	def __call__(self):
		folders = self._chosen_folders()
		if folders:
			self._store(folders, None)
