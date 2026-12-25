"""Rank file mentions while a FileMentionIndex grows, without importing fman."""
from collections.abc import Iterable
from core.file_mention_index import FileMentionIndex, IndexEntry
from core.index_scan import IndexScan
from core.quicksearch_matchers import basename_contains_chars, \
	basename_starts_with, contains_substring, contains_words
from itertools import chain, islice

RESULT_LIMIT = 200
_MATCHERS = (
	basename_starts_with, contains_substring, contains_words,
	basename_contains_chars
)
# (entry, rel_path, highlight indices into rel_path)
MentionHit = tuple[IndexEntry, str, list[int]]


def rank_mentions(
	entries: Iterable[IndexEntry], query: str, result_limit: int | None = None
) -> list[MentionHit]:
	"""Return ranked (entry, rel_path, highlight) triples for a plain list."""
	if result_limit is None:
		result_limit = RESULT_LIMIT
	query = query.lower()
	buckets = [[] for _ in _MATCHERS]
	for entry in entries:
		if len(buckets[0]) >= result_limit:
			break
		_append_entry(buckets, entry, query, result_limit)
	return _flatten(buckets, result_limit)


class MentionSearch(IndexScan):
	"""Hold ranked mention triples for the latest query on a background thread."""
	def __init__(
		self, index: FileMentionIndex, delay_seconds: float = 0
	) -> None:
		self._buckets = []
		super().__init__(index, delay_seconds)
	def _parse(self, query):
		return query.lower()
	def _reset(self):
		self._buckets = [[] for _ in _MATCHERS]
	def snapshot(self) -> list[MentionHit]:
		with self._lock:
			return _flatten(self._buckets, RESULT_LIMIT)
	def _scan_entry(self, generation, entry, query):
		with self._lock:
			if generation != self._generation:
				return False
			bucket = _append_entry(
				self._buckets, entry, query, RESULT_LIMIT
			)
			full = len(self._buckets[0]) >= RESULT_LIMIT
			if full:
				self._done = True
		if bucket is not None:
			self._notify(force=full)
		return not full


def _flatten(buckets, result_limit):
	# Each bucket holds up to the limit, so the total needs its own cap.
	return list(islice(chain.from_iterable(buckets), result_limit))


def _append_entry(buckets, entry, query, result_limit):
	"""Return the matching bucket index, or None when no matcher hits."""
	path = entry.rel_path
	text = path.lower()
	for i, matcher in enumerate(_MATCHERS):
		highlight = matcher(text, query)
		if highlight is None:
			continue
		if len(buckets[i]) < result_limit:
			buckets[i].append((entry, path, highlight))
		return i
	return None
