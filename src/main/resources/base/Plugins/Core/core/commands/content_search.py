"""The # content search popup: find lines inside the files below this folder.

The sibling of the @ file mention popup (core/commands/file_mention.py),
which finds names: the input starts with `#`, typing `@` at its start
switches to @, and deleting the marker switches to Go To (see
core/palette_switch.py). The rows come from a ContentSearch that reads the
files of the @ walk while the popup is open, so near hits show up first.
Enter opens the text viewer at the hit's line.
"""
from core.commands.file_mention import excluded_folders
from core.commands.util import is_file_url
from core.content_search import ContentSearch
from core.file_mention_index import FileMentionIndex
from core.palette_switch import CONTENT_PREFIX, CONTENT_SEARCH, GO_TO, \
	content_query_exit, run_palette_switch, strip_content_prefix, \
	switch_exit_keys
from core.textviewer import show_text_viewer
from core.textviewer_io import is_text_file
from fman import DirectoryPaneCommand, QuicksearchExit, QuicksearchItem, \
	show_quicksearch, show_status_message, translate
from fman.localization_keys import CONTENT_SEARCH_LOCAL_ONLY, \
	CONTENT_SEARCH_TITLE
from fman.url import as_human_readable, as_url, dirname

import os

__all__ = ['SearchFileContents']

class SearchFileContents(DirectoryPaneCommand):
	aliases = ('Search file contents', 'Find in files')
	def __call__(self, query='', continue_typing=False):
		url = self.pane.get_path()
		if not is_file_url(url):
			show_status_message(
				translate(CONTENT_SEARCH_LOCAL_ONLY), timeout_secs=3
			)
			return
		shown_query = CONTENT_PREFIX + strip_content_prefix(query)
		index = FileMentionIndex(as_human_readable(url), excluded_folders())
		index.start()
		search = ContentSearch(index)
		def get_items(text):
			search.search(strip_content_prefix(text))
			return suggest_contents(search.snapshot())
		try:
			result = show_quicksearch(
				get_items, query=shown_query,
				title=translate(CONTENT_SEARCH_TITLE),
				set_refresh=search.set_refresh,
				exit_keys=switch_exit_keys(CONTENT_SEARCH, GO_TO),
				query_exit=content_query_exit,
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
		# The file may have changed since it was searched.
		if is_text_file(hit.path):
			show_text_viewer(self.pane, hit_url, line=hit.line_number)
		else:
			self.pane.set_path(
				dirname(hit_url), lambda: self.pane.place_cursor_at(hit_url)
			)

def suggest_contents(hits):
	"""Rows for ContentHit `hits`, titled `rel/path:line  text`."""
	return [_make_row(hit) for hit in hits]

def _make_row(hit):
	location = '%s:%d  ' % (hit.rel_path.replace(os.sep, '/'), hit.line_number)
	highlight = [i + len(location) for i in hit.highlight]
	return QuicksearchItem(hit, location + hit.text, highlight=highlight)
