"""
Searches the contents of the files below one folder for the # popup
(core/commands/content_search.py), on a background thread.

It does not walk the folder itself: it reads the files a FileMentionIndex
(the @ popup's level-by-level walk) lists, as that walk produces them. So
near files show their hits first, and the @ exclusions (`.git`,
`node_modules`, ...) apply here too without a second walk to keep in step.

Files are skipped under the same rules as the text viewer's (over 2 MB, or a
NUL byte in the first chunk), so every hit can be opened at its line there.

No fman import (like file_mention_index.py), so it is testable without Qt.
"""
from collections import namedtuple
from core.index_scan import IndexScan
from core.quicksearch_matchers import contains_words
from core.textviewer_io import SNIFF_BYTES, decode_for_display, read_capped

ContentHit = namedtuple(
	'ContentHit', ('path', 'rel_path', 'line_number', 'text', 'highlight')
)

# Rows are rebuilt per keystroke on the GUI thread; nobody scrolls past this.
# Scanning also stops here, so a common word returns fast.
RESULT_LIMIT = 200
SNIPPET_LENGTH = 160
# Characters kept in front of a hit that is too far right to show otherwise.
SNIPPET_LEAD_IN = 20
ELLIPSIS = '…'


def read_searchable(path):
	"""The text of `path`, or None when the viewer would not show it."""
	try:
		data, truncated = read_capped(path)
	except OSError:
		return None
	# The is_text_file rule, applied to the bytes already read:
	if truncated or b'\x00' in data[:SNIFF_BYTES]:
		return None
	return decode_for_display(data, False)

def find_lines(text, words):
	"""
	(line_number, line) for the lines of `text` holding every one of the
	lower-case `words`, 1-based. Splits on \\n and drops a trailing \\r, so the
	numbers match the viewer's blocks.
	"""
	if not words:
		return []
	lowered = text.lower()
	if not all(word in lowered for word in words):
		return []
	result = []
	for number, line in enumerate(text.split('\n'), 1):
		if line.endswith('\r'):
			line = line[:-1]
		lowered_line = line.lower()
		if all(word in lowered_line for word in words):
			result.append((number, line))
	return result

def line_highlight(line, query):
	"""Indices of `query`'s words in `line`, for the row's highlight."""
	lowered = line.lower()
	# Some characters change length when lowered; no highlight beats a wrong one.
	if len(lowered) != len(line):
		return []
	return contains_words(lowered, query.lower()) or []

def snippet(line, highlight):
	"""
	(text, highlight) of `line` cut for one row: leading whitespace gone, at
	most SNIPPET_LENGTH characters, starting shortly before the first hit
	when that hit lies too far right to be seen.
	"""
	start = len(line) - len(line.lstrip())
	prefix = ''
	if highlight and min(highlight) - start >= SNIPPET_LENGTH - SNIPPET_LEAD_IN:
		start = min(highlight) - SNIPPET_LEAD_IN
		prefix = ELLIPSIS
	text = prefix + line[start:start + SNIPPET_LENGTH - len(prefix)]
	shift = len(prefix) - start
	shifted = [i + shift for i in highlight if len(prefix) <= i + shift < len(text)]
	return text, shifted

class ContentSearch(IndexScan):
	"""
	Holds the hits for the latest query. Each new query bumps a generation;
	the thread drops the scan of an older one and starts over from the first
	file. One thread per popup, ended by stop().
	"""
	def __init__(self, index, delay_seconds: float = 0):
		self._hits = []
		self._files_read = 0
		super().__init__(index, delay_seconds)
	@property
	def files_read(self):
		with self._lock:
			return self._files_read
	def _parse(self, query):
		words = tuple(query.lower().split())
		return words or None
	def _reset(self):
		self._hits = []
		self._files_read = 0
	def _scan_entry(self, generation, entry, words):
		# shortcut: files are re-read for every query and the OS file cache
		# keeps that fast; add an in-memory cache if large repositories feel
		# slow.
		# False when the result limit ends this scan.
		if entry.is_dir:
			return True
		text = read_searchable(entry.path)
		lines = find_lines(text, words) if text is not None else []
		query = ' '.join(words)
		with self._lock:
			if generation != self._generation:
				return False
			self._files_read += 1
			for line_number, line in lines[:RESULT_LIMIT - len(self._hits)]:
				shown, highlight = snippet(line, line_highlight(line, query))
				self._hits.append(ContentHit(
					entry.path, entry.rel_path, line_number, shown, highlight
				))
			full = len(self._hits) >= RESULT_LIMIT
			if full:
				self._done = True
		# Also without hits, so the popup's files-read count keeps moving.
		self._notify(force=full)
		return not full
