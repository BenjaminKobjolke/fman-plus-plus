from core.commands.file_mention import suggest_mentions
from core.file_mention_index import IndexEntry
from core.mention_search import MentionSearch, rank_mentions
from threading import Event
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

_WAIT_SECONDS = 10


def _entry(rel_path):
	return IndexEntry('/root/' + rel_path, rel_path, False)


class _Index:
	def __init__(self, entries=(), done=True):
		self.entries = list(entries)
		self.done = done

	def snapshot(self):
		return list(self.entries)


class MentionSearchTest(TestCase):
	def setUp(self):
		self.searches = []

	def tearDown(self):
		for search in self.searches:
			search.stop()
			search._thread.join(_WAIT_SECONDS)

	def test_matches_suggest_mentions_across_matcher_buckets(self):
		entries = [
			_entry('abc def_start'),
			_entry('x-abc def-file'),
			_entry('x-abc/def-file'),
		]
		self.assertEqual(
			self._suggested(entries, 'abc def'),
			self._run(entries, 'abc def')
		)

		entries = [
			_entry('ab_start'), _entry('x-ab-file'), _entry('x-a_b-file')
		]
		self.assertEqual(
			self._suggested(entries, 'ab'), self._run(entries, 'ab')
		)

	def test_new_query_drops_hits_from_the_older_query(self):
		entries = [_entry('needle.md'), _entry('other.md')]
		search = self._start(_Index(entries))
		self._wait_done(search, 'needle')
		self._wait_done(search, 'other')
		self.assertEqual([entries[1]], [row[0] for row in search.snapshot()])

	def test_entries_added_during_walk_are_matched(self):
		index = _Index([_entry('first-hit.md')], done=False)
		search = self._start(index)
		refresh = Event()
		search.set_refresh(refresh.set)
		search.search('hit')
		self.assertTrue(refresh.wait(_WAIT_SECONDS), 'initial hit was not found')
		index.entries.append(_entry('later-hit.md'))
		index.done = True
		self._wait_done(search, 'hit')
		self.assertEqual(
			['first-hit.md', 'later-hit.md'],
			[row[1] for row in search.snapshot()]
		)

	def test_scan_stops_when_best_bucket_reaches_result_limit(self):
		class GuardedEntry:
			def __init__(self, rel_path):
				self._rel_path = rel_path
				self.examined = False

			@property
			def rel_path(self):
				self.examined = True
				return self._rel_path

		entries = [_entry('hit%d' % i) for i in range(3)]
		last = GuardedEntry('hit-after-limit')
		with patch('core.mention_search.RESULT_LIMIT', 3):
			search = self._start(_Index(entries + [last]))
			self._wait_done(search, 'hit')
			self.assertEqual(3, len(search.snapshot()))
		self.assertFalse(last.examined)

	def test_hits_across_buckets_are_capped_at_result_limit(self):
		# 'ab' starts the first basename, is inside the second, spread in the third.
		entries = [_entry('ab1'), _entry('x-ab'), _entry('a_b'), _entry('ab2')]
		with patch('core.mention_search.RESULT_LIMIT', 2):
			self.assertEqual(
				['ab1', 'ab2'], [row[1] for row in rank_mentions(entries, 'ab')]
			)
			search = self._start(_Index(entries))
			self._wait_done(search, 'ab')
			self.assertEqual(['ab1', 'ab2'], [row[1] for row in search.snapshot()])

	def test_empty_query_returns_first_entries_up_to_limit(self):
		entries = [_entry('file%d.md' % i) for i in range(5)]
		with patch('core.mention_search.RESULT_LIMIT', 3):
			search = self._start(_Index(entries))
			self._wait_done(search, '')
			self.assertEqual(entries[:3], [row[0] for row in search.snapshot()])

	def _suggested(self, entries, query):
		return [
			(item.value, item.title, item.highlight)
			for item in suggest_mentions(entries, query)
		]

	def _run(self, entries, query):
		search = self._start(_Index(entries))
		self._wait_done(search, query)
		return search.snapshot()

	def _start(self, index):
		search = MentionSearch(index)
		self.searches.append(search)
		return search

	def _wait_done(self, search, query):
		refresh = Event()
		search.set_refresh(refresh.set)
		search.search(query)
		deadline = monotonic() + _WAIT_SECONDS
		while not search.done:
			remaining = deadline - monotonic()
			self.assertGreater(remaining, 0, 'search did not finish')
			refresh.wait(min(remaining, 0.05))
			refresh.clear()
		return search.snapshot()
