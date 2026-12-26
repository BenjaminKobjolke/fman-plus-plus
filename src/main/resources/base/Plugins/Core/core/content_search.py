"""
Searches the contents of the files below one folder for the # popup
(core/commands/content_search.py), on a background thread.

It does not walk the folder itself: it reads the files a FileMentionIndex
(the @ popup's level-by-level walk) lists, as that walk produces them. So
near files show their hits first, and the @ exclusions (`.git`,
`node_modules`, ...) apply here too without a second walk to keep in step.

Plain text search skips files over 2 MB and uses the text viewer's binary
check. Optional document search reads Office and PDF text as searchable units.

No fman import (like file_mention_index.py), so it is testable without Qt.
"""
from collections import namedtuple
from collections.abc import Iterable, Iterator
from core.document_text import document_lines, is_document
from core.file_mention_index import FileMentionIndex
from core.index_scan import IndexScan
from core.quicksearch_matchers import contains_words
from core.textviewer_io import (
	SNIFF_BYTES, decode_for_display, looks_like_text, read_capped,
)

ContentHit = namedtuple(
	'ContentHit', ('path', 'rel_path', 'line_number', 'text', 'highlight')
)

# Rows are rebuilt per keystroke on the GUI thread; nobody scrolls past this.
# Scanning also stops here, so a common word returns fast.
RESULT_LIMIT = 200
DOCUMENT_CACHE_MAX_CHARS = 50_000_000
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
	if truncated or not looks_like_text(data[:SNIFF_BYTES]):
		return None
	return decode_for_display(data, False)

def find_lines(
	text: str | Iterable[str], words: tuple[str, ...], *, limit: int | None = None,
) -> list[tuple[int, str]]:
	"""
	Return 1-based matches holding every lower-case word. Plain text splits
	on \\n to match the viewer's blocks. Extracted document units stay whole.
	"""
	if not words:
		return []
	if isinstance(text, str):
		lowered = text.lower()
		if not all(word in lowered for word in words):
			return []
		text = text.split('\n')
	result = []
	for number, line in enumerate(text, 1):
		# Keep reading the document so its completed extraction can be cached.
		if len(result) == limit:
			continue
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
	def __init__(
		self, index: FileMentionIndex, delay_seconds: float = 0,
		documents: bool = False,
	) -> None:
		self._hits = []
		self._files_read = 0
		self._documents = documents
		self._document_cache: dict[str, list[str]] = {}
		self._document_cache_remaining = DOCUMENT_CACHE_MAX_CHARS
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
		# False when the result limit ends this scan.
		if entry.is_dir:
			return True
		document = self._documents and is_document(entry.path)
		if document:
			lines = find_lines(
				self._read_document(entry.path, generation), words, limit=RESULT_LIMIT
			)
		else:
			text = read_searchable(entry.path)
			lines = find_lines(text, words) if text is not None else []
		query = ' '.join(words)
		with self._lock:
			if self._is_stale(generation):
				return False
			self._files_read += 1
			for line_number, line in lines[:RESULT_LIMIT - len(self._hits)]:
				shown, highlight = snippet(line, line_highlight(line, query))
				self._hits.append(ContentHit(
					entry.path, entry.rel_path, None if document else line_number,
					shown, highlight,
				))
			full = len(self._hits) >= RESULT_LIMIT
			if full:
				self._done = True
		# Also without hits, so the popup's files-read count keeps moving.
		self._notify(force=full)
		return not full
	def _read_document(self, path: str, generation: int) -> Iterator[str]:
		if path in self._document_cache:
			for line in self._document_cache[path]:
				if self._is_stale(generation):
					return
				yield line
			return
		# Charge one character per entry and per line to bound empty text too.
		remaining = self._document_cache_remaining - 1
		lines = []
		for line in document_lines(path):
			if self._is_stale(generation):
				return
			if remaining >= 0:
				remaining -= len(line) + 1
				if remaining < 0:
					lines.clear()
				else:
					lines.append(line)
			yield line
		if remaining >= 0 and not self._is_stale(generation):
			self._document_cache[path] = lines
			self._document_cache_remaining = remaining
