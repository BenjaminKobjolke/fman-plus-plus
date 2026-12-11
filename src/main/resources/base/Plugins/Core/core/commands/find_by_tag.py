"""Palette commands that search file comments and folder colours like tags.

Find by comment lists the files and folders below this folder whose
descript.ion comment contains the query; a tag such as `#export` is just
comment text. Find by colour lists the coloured folders below this folder.
See docs/functions/find-by-tag.md.
"""
from core.commands.file_mention import RESULT_LIMIT, excluded_folders, \
	jump_to
from core.commands.folder_colors import get_color_items
from core.commands.util import is_file_url
from core.comment_index import CommentIndex
from core.folder_colors import NO_COLOR, load_colors
from core.quicksearch_matchers import contains_chars, contains_substring, \
	contains_words, matched_in_order
from fman import PLATFORM, DirectoryPaneCommand, QuicksearchItem, \
	show_quicksearch, show_status_message, translate
from fman.fs import is_dir
from fman.localization_keys import COLORED_FOLDERS_TITLE, \
	FILE_MENTION_LOCAL_ONLY, FIND_BY_COMMENT_TITLE, NO_COLORED_FOLDERS
from fman.url import as_human_readable, as_url

import os

__all__ = ['FindByColor', 'FindByComment']

_COMMENT_MATCHERS = (contains_substring, contains_words, contains_chars)

class FindByComment(DirectoryPaneCommand):
	def __call__(self):
		url = self.pane.get_path()
		if not is_file_url(url):
			show_status_message(translate(FILE_MENTION_LOCAL_ONLY), timeout_secs=3)
			return
		index = CommentIndex(as_human_readable(url), excluded_folders())
		index.start()
		try:
			result = show_quicksearch(
				lambda query: suggest_comments(index.snapshot(), query),
				title=translate(FIND_BY_COMMENT_TITLE),
				set_refresh=index.set_refresh
			)
		finally:
			index.stop()
		if result and result[1] is not None:
			entry = result[1]
			jump_to(self.pane, as_url(entry.path), entry.is_dir)

class FindByColor(DirectoryPaneCommand):
	aliases = ('Find by colour',)

	def __call__(self):
		url = self.pane.get_path()
		if not is_file_url(url):
			show_status_message(translate(FILE_MENTION_LOCAL_ONLY), timeout_secs=3)
			return
		picked = show_quicksearch(_color_items)
		if not picked:
			return
		# Stored URLs of moved or deleted folders stay in the setting.
		folders = [
			folder for folder in colored_folders_below(load_colors(), url, picked[1])
			if is_dir(folder)
		]
		if not folders:
			show_status_message(translate(NO_COLORED_FOLDERS), timeout_secs=3)
			return
		result = show_quicksearch(
			lambda query: _suggest_folders(folders, url, query),
			title=translate(COLORED_FOLDERS_TITLE)
		)
		if result and result[1] is not None:
			# Select the folder in its parent rather than opening it.
			jump_to(self.pane, result[1], is_dir=False)

def suggest_comments(entries, query):
	"""Rows for `query` over CommentEntry `entries`, matched on the comment."""
	rows = matched_in_order(
		_COMMENT_MATCHERS, ((entry.comment, entry) for entry in entries),
		query, _make_comment_row
	)
	return rows[:RESULT_LIMIT]

def colored_folders_below(colors, url, color):
	"""Sorted folder URLs in `colors` with `color`, strictly below `url`."""
	prefix = _normalize(url.rstrip('/') + '/')
	return sorted(
		folder for folder, name in colors.items()
		if name == color and _normalize(folder).startswith(prefix)
	)

def _normalize(url):
	return url.lower() if PLATFORM == 'Windows' else url

def _make_comment_row(entry, comment, highlight):
	# The highlight indices point into the comment, not the title: drop them.
	title = entry.rel_path.replace(os.sep, '/') + ('/' if entry.is_dir else '')
	return QuicksearchItem(entry, title, hint=comment.split('\n', 1)[0])

def _color_items(query):
	return [item for item in get_color_items(query) if item.value != NO_COLOR]

def _suggest_folders(folders, url, query):
	start = len(url.rstrip('/')) + 1
	pairs = ((folder[start:], folder) for folder in folders)
	if not query.strip():
		return [QuicksearchItem(folder, rel) for rel, folder in pairs]
	return matched_in_order(
		(contains_words,), pairs, query,
		lambda folder, rel, highlight: QuicksearchItem(folder, rel, highlight)
	)
