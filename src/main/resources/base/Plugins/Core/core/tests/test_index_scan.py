from core.file_mention_index import IndexEntry
from core.index_scan import IndexScan
from threading import Event
from unittest import TestCase

_WAIT_SECONDS = 5
# Long enough that no test can pass by waiting it out.
_LONG_DELAY_SECONDS = 60


class MutableIndex:
	def __init__(self):
		self.entries = [IndexEntry('one', 'one', False)]
		self.version = 0
		self.done = False
		self.changed = Event()
	def snapshot(self):
		return list(self.entries)


class CollectingScan(IndexScan):
	def __init__(self, index):
		self._hits = []
		self.first_pass = Event()
		super().__init__(index)
	def _parse(self, query):
		return query
	def _scan_entry(self, generation, entry, key):
		self._hits.append(entry.rel_path)
		if entry.rel_path == 'one':
			self.first_pass.set()
			self._index.changed.wait(2)
		return True
	def _reset(self):
		self._hits = []


class QueryRecordingScan(IndexScan):
	"""Records the query of every scan; the index holds a single entry."""
	def __init__(self, delay_seconds):
		self.scanned = []
		self.finished = Event()
		index = MutableIndex()
		index.done = True
		super().__init__(index, delay_seconds)
		self.set_refresh(self.finished.set)
	def _parse(self, query):
		return query
	def _scan_entry(self, generation, entry, key):
		self.scanned.append(key)
		return True
	def _reset(self):
		pass


class IndexScanTest(TestCase):
	def test_version_change_restarts_scan_from_zero(self):
		index = MutableIndex()
		scan = CollectingScan(index)
		scan.search('query')
		self.assertTrue(scan.first_pass.wait(2))
		index.entries = [
			IndexEntry('one', 'one', False),
			IndexEntry('two', 'two', False),
		]
		index.version = 1
		index.done = True
		index.changed.set()
		for _ in range(100):
			if scan.done:
				break
			scan._stop.wait(0.02)
		self.assertEqual(['one', 'two'], scan.snapshot())
		scan.stop()
	def test_first_query_is_not_delayed(self):
		self._scan_first_query(_LONG_DELAY_SECONDS)
	def test_quick_queries_cause_one_scan_for_the_last_one(self):
		scan = self._scan_first_query(1)
		for query in ('a', 'ab', 'abc'):
			scan.search(query)
			# Time enough for a scan that does not wait for a pause.
			self.assertFalse(scan.finished.wait(0.05))
		self.assertFalse(scan.done)
		self.assertTrue(scan.finished.wait(_WAIT_SECONDS))
		self.assertEqual(['first', 'abc'], scan.scanned)
		self.assertTrue(scan.done)
	def test_stop_ends_the_thread_during_the_wait(self):
		scan = self._scan_first_query(_LONG_DELAY_SECONDS)
		scan.search('second')
		self.assertFalse(scan.finished.wait(0.05))
		scan.stop()
		scan._thread.join(_WAIT_SECONDS)
		self.assertFalse(scan._thread.is_alive())
		self.assertEqual(['first'], scan.scanned)
	def _scan_first_query(self, delay_seconds):
		scan = QueryRecordingScan(delay_seconds)
		self.addCleanup(scan.stop)
		scan.search('first')
		self.assertTrue(scan.finished.wait(_WAIT_SECONDS))
		self.assertEqual(['first'], scan.scanned)
		scan.finished.clear()
		return scan
