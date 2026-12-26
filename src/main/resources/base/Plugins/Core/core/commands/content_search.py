"""The # content search popup: find lines inside the files below this folder.

The sibling of the @ file mention popup (core/commands/file_mention.py),
which finds names: the input starts with `#`, typing `@` at its start
switches to @, and deleting the marker switches to Go To (see
core/palette_switch.py). The rows come from a ContentSearch that reads the
files of the @ walk while the popup is open, so near hits show up first.
Enter opens the text viewer at the hit's line, or selects the commented file
when a hit is in a descript.ion. For a document hit, Enter selects or opens
the file according to the Core setting.
"""
from core.commands.file_mention import excluded_folders, file_index_db, \
	file_index_options, file_index_max_entries, jump_to, progress_texts
from core.commands.util import is_file_url
from core.content_search import ContentSearch, read_searchable
from core.descript_ion import DESCRIPT_ION, name_on_line
from core.document_text import (
	SEARCH_DOCUMENTS_ENTER_SETTING, SEARCH_DOCUMENTS_SETTING,
)
from core.file_mention_index import FileMentionIndex
from core.palette_switch import CONTENT_PREFIX, CONTENT_SEARCH, GO_TO, \
	content_query_exit, run_palette_switch, strip_content_prefix, \
	switch_exit_keys
from core.quicksearch_progress import SETTING_KEY as PROGRESS_SETTING, \
	content_progress, normalize_mode
from core.settings import SETTINGS_FILE, get_setting, save_setting
from core.textviewer import show_text_viewer
from core.textviewer_io import is_text_file
from fman import ApplicationCommand, DirectoryPaneCommand, QuicksearchExit, \
	QuicksearchItem, show_quicksearch, show_status_message, translate
from fman.impl.typing_delay import typing_delay_ms
from fman.localization_keys import CONTENT_SEARCH_LOCAL_ONLY, \
	CONTENT_SEARCH_TITLE
from fman.url import as_human_readable, as_url

import os

__all__ = ['SearchFileContents', 'ToggleDocumentSearch']

class SearchFileContents(DirectoryPaneCommand):
	aliases = ('Search file contents',)
	def __call__(self, query='', continue_typing=False):
		url = self.pane.get_path()
		if not is_file_url(url):
			show_status_message(
				translate(CONTENT_SEARCH_LOCAL_ONLY), timeout_secs=3
			)
			return
		shown_query = CONTENT_PREFIX + strip_content_prefix(query)
		mode = normalize_mode(get_setting(
			SETTINGS_FILE, PROGRESS_SETTING, 'count'
		))
		index = FileMentionIndex(
			as_human_readable(url), excluded_folders(),
			db=file_index_db(), options=file_index_options(),
			max_entries=file_index_max_entries()
		)
		index.start()
		search = ContentSearch(
			index, delay_seconds=typing_delay_ms() / 1000,
			documents=_document_search_enabled(),
		)
		latest_query = ['']
		def get_items(text):
			latest_query[0] = strip_content_prefix(text)
			search.search(latest_query[0])
			# Before the snapshot: a scan that ends in between is not empty.
			done = search.done
			hits = search.snapshot()
			if not hits and not done:
				return None
			return suggest_contents(hits)
		texts = progress_texts()
		def get_progress():
			return content_progress(
				mode, latest_query[0], search.files_read, index.count(),
				search.done, index.done, texts, checking=index.checking
			)
		try:
			result = show_quicksearch(
				get_items, query=shown_query,
				title=translate(CONTENT_SEARCH_TITLE),
				set_refresh=search.set_refresh,
				exit_keys=switch_exit_keys(CONTENT_SEARCH, GO_TO),
				query_exit=content_query_exit,
				get_progress=get_progress if mode != 'off' else None,
				select_from=(
					len(shown_query) if continue_typing else len(CONTENT_PREFIX)
				)
			)
		finally:
			search.stop()
			index.stop()
		if not result:
			return
		if isinstance(result, QuicksearchExit):
			run_palette_switch(self.pane, result)
			return
		hit = result[1]
		if hit is not None:
			self._open(hit)
	def _open(self, hit):
		hit_url = as_url(hit.path)
		if hit.line_number is None:
			mode = get_setting(SETTINGS_FILE, SEARCH_DOCUMENTS_ENTER_SETTING)
			if mode == 'open':
				self.pane.run_command('open_file', {'url': hit_url})
			else:
				jump_to(self.pane, hit_url, False)
			return
		name = _commented_name(hit)
		if name is not None:
			jump_to(
				self.pane,
				as_url(os.path.join(os.path.dirname(hit.path), name)),
				False
			)
			return
		# The file may have changed since it was searched.
		if is_text_file(hit.path):
			show_text_viewer(self.pane, hit_url, line=hit.line_number)
		else:
			jump_to(self.pane, hit_url, False)

class ToggleDocumentSearch(ApplicationCommand):
	"""Switch Office and PDF content search on or off."""
	aliases = ('Toggle document content search',)
	def __call__(self) -> None:
		enabled = not _document_search_enabled()
		save_setting(SETTINGS_FILE, SEARCH_DOCUMENTS_SETTING, enabled)
		state = 'on' if enabled else 'off'
		show_status_message('Document content search: ' + state, timeout_secs=3)

def _document_search_enabled() -> bool:
	return get_setting(SETTINGS_FILE, SEARCH_DOCUMENTS_SETTING, False) is True

def _commented_name(hit):
	if os.path.basename(hit.path).lower() != DESCRIPT_ION:
		return None
	text = read_searchable(hit.path)
	if text is None:
		return None
	line_index = hit.line_number - 1
	lines = text.split('\n')
	if line_index < 0 or line_index >= len(lines):
		return None
	line = lines[line_index]
	if line.endswith('\r'):
		line = line[:-1]
	return name_on_line(line)

def suggest_contents(hits):
	"""Rows with each hit's location and matching text."""
	return [_make_row(hit) for hit in hits]

def _make_row(hit):
	location = hit.rel_path.replace(os.sep, '/')
	if hit.line_number is not None:
		location += f':{hit.line_number}'
	location += '  '
	highlight = [i + len(location) for i in hit.highlight]
	return QuicksearchItem(hit, location + hit.text, highlight=highlight)
