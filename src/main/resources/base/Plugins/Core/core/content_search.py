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
from core.file_mention_index import REFRESH_INTERVAL_SECONDS
from core.quicksearch_matchers import contains_words
from core.textviewer_io import SNIFF_BYTES, decode_for_display, read_capped
from threading import Event, Lock, Thread
from time import monotonic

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
# How long the scan waits for the still-running walk to list more files.
CATCH_UP_SECONDS = 0.05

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

class ContentSearch:
	"""
	Holds the hits for the latest query. Each new query bumps a generation;
	the thread drops the scan of an older one and starts over from the first
	file. One thread per popup, ended by stop().
	"""
	def __init__(self, index):
		self._index = index
		self._lock = Lock()
		self._generation = 0
		self._words = ()
		self._hits = []
		self._done = True
		self._wake = Event()
		self._stop = Event()
		self._refresh = None
		self._last_refresh = 0
		self._thread = Thread(target=self._run, daemon=True)
		self._thread.start()
	def search(self, query):
		words = tuple(query.lower().split())
		with self._lock:
			if words == self._words:
				return
			self._words = words
			self._generation += 1
			self._hits = []
			self._done = not words
		self._wake.set()
	def snapshot(self):
		with self._lock:
			return list(self._hits)
	@property
	def done(self):
		"""Whether the latest query's scan has finished."""
		return self._done
	def set_refresh(self, fn):
		self._refresh = fn
	def stop(self):
		self._stop.set()
		self._wake.set()
	def _run(self):
		while True:
			self._wake.wait()
			self._wake.clear()
			if self._stop.is_set():
				return
			with self._lock:
				generation, words = self._generation, self._words
			if words:
				self._scan(generation, words)
	def _scan(self, generation, words):
		# shortcut: files are re-read for every query and the OS file cache
		# keeps that fast; add an in-memory cache if large repositories feel
		# slow.
		position = 0
		while True:
			walk_done = self._index.done
			entries = self._index.snapshot()
			for entry in entries[position:]:
				if self._is_stale(generation):
					return
				if not entry.is_dir and not self._search_file(
					generation, entry, words
				):
					return
			position = len(entries)
			if walk_done:
				break
			if self._stop.wait(CATCH_UP_SECONDS):
				return
		with self._lock:
			if generation == self._generation:
				self._done = True
		self._notify(force=True)
	def _search_file(self, generation, entry, words):
		# False when the scan has to end: a newer query or the result limit.
		text = read_searchable(entry.path)
		lines = find_lines(text, words) if text is not None else []
		query = ' '.join(words)
		with self._lock:
			if generation != self._generation:
				return False
			for line_number, line in lines[:RESULT_LIMIT - len(self._hits)]:
				shown, highlight = snippet(line, line_highlight(line, query))
				self._hits.append(ContentHit(
					entry.path, entry.rel_path, line_number, shown, highlight
				))
			full = len(self._hits) >= RESULT_LIMIT
			if full:
				self._done = True
		if lines:
			self._notify(force=full)
		return not full
	def _is_stale(self, generation):
		return self._stop.is_set() or generation != self._generation
	def _notify(self, force=False):
		now = monotonic()
		if not force and now - self._last_refresh < REFRESH_INTERVAL_SECONDS:
			return
		self._last_refresh = now
		if self._refresh is not None:
			self._refresh()
