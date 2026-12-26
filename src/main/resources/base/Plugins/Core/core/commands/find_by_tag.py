"""Palette commands that search comments and name colours like tags.

Find by comment lists the files and folders below this folder whose
descript.ion comment contains the query; a tag such as `#export` is just
comment text. Find by colour lists the coloured items below this folder,
each with its colour; the list's first row picks one colour to list alone.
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
from fman.fs import exists
from fman.localization_keys import COLORED_ITEMS_TITLE, \
	FILE_MENTION_LOCAL_ONLY, FIND_BY_COLOR_PICK, FIND_BY_COMMENT_TITLE, \
	NO_COLORED_ITEMS
from fman.url import as_human_readable, as_url, splitscheme

import os

__all__ = ['FindByColor', 'FindByComment']

_COMMENT_MATCHERS = (contains_substring, contains_words, contains_chars)

# Value of the "Show only one colour…" row; no item URL can equal it.
_PICK_COLOR = object()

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

	def __call__(self) -> None:
		url = self.pane.get_path()
		if not is_file_url(url):
			show_status_message(translate(FILE_MENTION_LOCAL_ONLY), timeout_secs=3)
			return
		items = _existing_colored_items(url)
		if not items:
			show_status_message(translate(NO_COLORED_ITEMS), timeout_secs=3)
			return
		pick_row = QuicksearchItem(_PICK_COLOR, translate(FIND_BY_COLOR_PICK))
		result = _show_colored_items(items, url, (pick_row,))
		if result and result[1] is _PICK_COLOR:
			picked = show_quicksearch(_color_items)
			if not picked:
				return
			items = [pair for pair in items if pair[1] == picked[1]]
			if not items:
				show_status_message(translate(NO_COLORED_ITEMS), timeout_secs=3)
				return
			result = _show_colored_items(items, url)
		if result and result[1] is not None:
			# Select directory results in their parent too.
			jump_to(self.pane, result[1], is_dir=False)

def suggest_comments(entries, query):
	"""Rows for `query` over CommentEntry `entries`, matched on the comment."""
	rows = matched_in_order(
		_COMMENT_MATCHERS, ((entry.comment, entry) for entry in entries),
		query, _make_comment_row
	)
	return rows[:RESULT_LIMIT]

def _colored_items_below(colors: dict[str, str], url: str) -> list[tuple[str, str]]:
	"""Sorted (item URL, colour) pairs in the stored colours below the URL."""
	prefix = _normalize(_descendant_prefix(url))
	items = []
	for item, name in colors.items():
		normalized = _normalize(item)
		if normalized != prefix and normalized.startswith(prefix):
			items.append((item, name))
	return sorted(items)

# Preserve imports of the original path filter, which never checked item type.
colored_folders_below = _colored_items_below

def _existing_colored_items(url: str) -> list[tuple[str, str]]:
	return [
		(item, name) for item, name in _colored_items_below(load_colors(), url)
		if exists(item)
	]

def _show_colored_items(items, url, first=()):
	return show_quicksearch(
		lambda query: list(first) + _suggest_colored_items(items, url, query),
		title=translate(COLORED_ITEMS_TITLE)
	)

def _descendant_prefix(url: str) -> str:
	scheme, path = splitscheme(url)
	return scheme + (path.rstrip('/') + '/' if path else '')

def _normalize(url):
	return url.lower() if PLATFORM == 'Windows' else url

def _make_comment_row(entry, comment, highlight):
	# The highlight indices point into the comment, not the title: drop them.
	title = entry.rel_path.replace(os.sep, '/') + ('/' if entry.is_dir else '')
	return QuicksearchItem(entry, title, hint=comment.split('\n', 1)[0])

def _color_items(query):
	return [item for item in get_color_items(query) if item.value != NO_COLOR]

def _suggest_colored_items(items, url, query):
	start = len(_descendant_prefix(url))
	rows = [(item[start:], item, name) for item, name in items]
	if not query.strip():
		return [QuicksearchItem(item, rel, hint=name) for rel, item, name in rows]
	# Match path and colour together, so typing "green" narrows by colour; the
	# highlight points into that combined text, not the title: drop it.
	return matched_in_order(
		(contains_words,),
		((f'{rel} {name}', (item, rel, name)) for rel, item, name in rows),
		query,
		lambda row, text, highlight: QuicksearchItem(row[0], row[1], hint=row[2])
	)
