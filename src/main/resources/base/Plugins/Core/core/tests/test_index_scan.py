from core.file_mention_index import IndexEntry
from core.index_scan import IndexScan
from threading import Event
from unittest import TestCase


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
