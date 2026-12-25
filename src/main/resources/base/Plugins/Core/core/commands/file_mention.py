"""The @ file mention popup: fuzzy-find files and folders below this folder.

Like the @ picker of coding agents. The input starts with `@`, the way the
command palette's starts with `>`; deleting it switches to Go To, and typing
`@` in Go To switches here (see core/palette_switch.py). The rows come from
a FileMentionIndex that walks the folder level by level while the popup is
open, so near hits show up first and the list grows as the walk goes on. A
MentionSearch filters that index on a background thread, keeping matching off
the GUI thread.
"""
from core.commands.util import is_file_url
from core.file_index_db import FileIndexDb, FileIndexOptions, normalize_validate
from core.file_mention_index import MAX_ENTRIES
from core.file_mention_index import FileMentionIndex
from core.mention_search import MentionSearch, RESULT_LIMIT, \
	_MATCHERS as _MATCHERS, rank_mentions
from core.palette_switch import FILE_MENTION, GO_TO, MENTION_PREFIX, \
	mention_query_exit, run_palette_switch, strip_mention_prefix, \
	switch_exit_keys
from core.quicksearch_progress import SETTING_KEY as PROGRESS_SETTING, \
	mention_progress, normalize_mode
from core.settings import SETTINGS_FILE, get_setting
from fman import DATA_DIRECTORY, DirectoryPaneCommand, QuicksearchExit, \
	QuicksearchItem, show_quicksearch, show_status_message, translate
from fman.impl.typing_delay import typing_delay_ms
from fman.localization_keys import (
	FILE_MENTION_LOCAL_ONLY, FILE_MENTION_TITLE,
	QUICKSEARCH_PROGRESS_FILES, QUICKSEARCH_PROGRESS_INDEXING,
	QUICKSEARCH_PROGRESS_LIMIT, QUICKSEARCH_PROGRESS_SEARCHING,
	QUICKSEARCH_PROGRESS_SEARCHED, QUICKSEARCH_PROGRESS_CHECKING,
)
from fman.url import as_human_readable, as_url, dirname
from os.path import join
from threading import Lock

import os

__all__ = ['FileMention']

# The default list ships in Core Settings.json, so it lives in one place.
SETTING_KEY = 'file_mention_excluded'
_file_index_db = None
_file_index_db_lock = Lock()

def file_index_db():
	global _file_index_db
	if _file_index_db is None:
		with _file_index_db_lock:
			if _file_index_db is None:
				_file_index_db = FileIndexDb(
					join(DATA_DIRECTORY, 'Local', 'file_index.sqlite3')
				)
	return _file_index_db

def file_index_max_entries():
	value = get_setting(SETTINGS_FILE, 'file_index_max_entries', MAX_ENTRIES)
	is_valid = isinstance(value, int) and not isinstance(value, bool) and value > 0
	return value if is_valid else MAX_ENTRIES


def file_index_options():
	return FileIndexOptions(
		normalize_validate(get_setting(
			SETTINGS_FILE, 'file_index_validate', 'background'
		)),
		get_setting(SETTINGS_FILE, 'file_index_check_seconds', 300),
		get_setting(SETTINGS_FILE, 'file_index_max_age_days', 30),
	)


class FileMention(DirectoryPaneCommand):
	def __call__(self, query='', continue_typing=False):
		url = self.pane.get_path()
		if not is_file_url(url):
			show_status_message(translate(FILE_MENTION_LOCAL_ONLY), timeout_secs=3)
			return
		shown_query = MENTION_PREFIX + strip_mention_prefix(query)
		mode = normalize_mode(get_setting(
			SETTINGS_FILE, PROGRESS_SETTING, 'count'
		))
		index = FileMentionIndex(
			as_human_readable(url), excluded_folders(),
			db=file_index_db(), options=file_index_options(),
			max_entries=file_index_max_entries()
		)
		index.start()
		delay_ms = typing_delay_ms()
		search = MentionSearch(index, delay_seconds=delay_ms / 1000)
		def get_items(text):
			search.search(strip_mention_prefix(text))
			# Before the snapshot: a scan that ends in between is not empty.
			done = search.done
			hits = search.snapshot()
			if not hits and not done:
				return None
			return [
				_make_row(entry, rel_path, highlight)
				for entry, rel_path, highlight in hits
			]
		texts = progress_texts()
		def get_progress():
			return mention_progress(
				mode, index.count(), index.done, index.truncated, texts,
				checking=index.checking
			)
		try:
			result = show_quicksearch(
				get_items,
				query=shown_query, title=translate(FILE_MENTION_TITLE),
				set_refresh=search.set_refresh,
				exit_keys=switch_exit_keys(FILE_MENTION, GO_TO),
				query_exit=mention_query_exit,
				get_progress=get_progress if mode != 'off' else None,
				select_from=(
					len(shown_query) if continue_typing else len(MENTION_PREFIX)
				),
				hold_results_while_typing=delay_ms > 0
			)
		finally:
			search.stop()
			index.stop()
		if not result:
			return
		if isinstance(result, QuicksearchExit):
			run_palette_switch(self.pane, result)
			return
		entry = result[1]
		if entry is not None:
			jump_to(self.pane, as_url(entry.path), entry.is_dir)

def jump_to(pane, url, is_dir):
	"""Open folder `url`, or open the folder of file `url` with the cursor on it."""
	if is_dir:
		pane.set_path(url)
	else:
		pane.set_path(dirname(url), lambda: pane.place_cursor_at(url))

def suggest_mentions(entries, query):
	"""Rows for `query` over IndexEntry `entries`, best matches first."""
	return [
		_make_row(entry, rel_path, highlight)
		for entry, rel_path, highlight in rank_mentions(
			entries, strip_mention_prefix(query), result_limit=RESULT_LIMIT
		)
	]

def _make_row(entry, rel_path, highlight):
	# Highlight indices stay valid: replacing os.sep keeps the length.
	title = rel_path.replace(os.sep, '/') + ('/' if entry.is_dir else '')
	return QuicksearchItem(entry, title, highlight=highlight)

def excluded_folders():
	# Read on every open, so edits to the setting apply without a restart.
	names = get_setting(SETTINGS_FILE, SETTING_KEY, ())
	return frozenset(name.lower() for name in names)

def progress_texts():
	# Shared with the # popup (core/commands/content_search.py).
	return {
		'files': translate(QUICKSEARCH_PROGRESS_FILES),
		'indexing': translate(QUICKSEARCH_PROGRESS_INDEXING),
		'checking': translate(QUICKSEARCH_PROGRESS_CHECKING),
		'limit': translate(QUICKSEARCH_PROGRESS_LIMIT),
		'searching': translate(QUICKSEARCH_PROGRESS_SEARCHING),
		'searched': translate(QUICKSEARCH_PROGRESS_SEARCHED),
	}
