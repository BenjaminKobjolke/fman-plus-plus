from core.content_search import ContentSearch, find_lines, read_searchable, \
	snippet
from core.file_mention_index import FileMentionIndex
from core.textviewer_io import SNIFF_BYTES
from os.path import join
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

import os

_WAIT_SECONDS = 10

class FindLinesTest(TestCase):
	def test_numbers_lines_from_one_and_ignores_case(self):
		text = 'alpha\nBeta Gamma\ngamma\n'
		self.assertEqual(
			[(2, 'Beta Gamma'), (3, 'gamma')], find_lines(text, ('gamma',))
		)
	def test_every_word_must_be_on_the_same_line_in_any_order(self):
		text = 'foo only\nbar only\nbar and foo\n'
		self.assertEqual(
			[(3, 'bar and foo')], find_lines(text, ('foo', 'bar'))
		)
	def test_words_on_different_lines_find_nothing(self):
		self.assertEqual([], find_lines('foo\nbar\n', ('foo', 'bar')))
	def test_crlf_gives_the_same_numbers_and_no_carriage_return(self):
		self.assertEqual(
			find_lines('a\nb x\nc\n', ('x',)),
			find_lines('a\r\nb x\r\nc\r\n', ('x',))
		)
		self.assertEqual([(2, 'b x')], find_lines('a\r\nb x\r\n', ('x',)))
	def test_no_words_find_nothing(self):
		self.assertEqual([], find_lines('a\nb\n', ()))

class ReadSearchableTest(TestCase):
	def setUp(self):
		self._tmp = TemporaryDirectory()
	def tearDown(self):
		self._tmp.cleanup()
	def test_decodes_utf8_with_replacement(self):
		path = self._write('a.txt', 'café\n'.encode('utf-8') + b'\xff')
		self.assertEqual('café\n�', read_searchable(path))
	def test_skips_binary_files(self):
		path = self._write('a.bin', b'text' + b'\x00' + b'more')
		self.assertIsNone(read_searchable(path))
	def test_nul_after_the_sniffed_part_is_still_text(self):
		path = self._write('a.txt', b'a' * SNIFF_BYTES + b'\x00')
		self.assertIsNotNone(read_searchable(path))
	def test_skips_files_over_the_viewer_cap(self):
		path = self._write('big.txt', b'abc')
		with patch('core.textviewer_io.MAX_VIEW_BYTES', 2):
			self.assertIsNone(read_searchable(path))
	def test_unreadable_path_gives_none(self):
		self.assertIsNone(read_searchable(join(self._tmp.name, 'missing')))
	def _write(self, name, data):
		path = join(self._tmp.name, name)
		with open(path, 'wb') as f:
			f.write(data)
		return path

class SnippetTest(TestCase):
	def test_strips_leading_whitespace_and_shifts_highlight(self):
		self.assertEqual(('foo bar', [4, 5, 6]), snippet('\t  foo bar', [7, 8, 9]))
	def test_caps_the_length(self):
		text, _ = snippet('x' * 500, [0])
		self.assertEqual(160, len(text))
	def test_starts_before_a_far_right_hit(self):
		line = 'a' * 300 + 'needle' + 'b' * 10
		text, highlight = snippet(line, list(range(300, 306)))
		self.assertTrue(text.startswith('…'))
		self.assertEqual('needle', ''.join(text[i] for i in highlight))
		self.assertLessEqual(len(text), 160)
	def test_drops_highlight_cut_off_by_the_cap(self):
		_, highlight = snippet('x' * 10 + 'y' * 200, [5, 200])
		self.assertEqual([5], highlight)

class ContentSearchTest(TestCase):
	def setUp(self):
		self._tmp = TemporaryDirectory()
		self.root = self._tmp.name
		self._write('top.txt', 'the needle is here\n')
		self._write('a/b/deep.txt', 'first\nanother needle\n')
		self._write('node_modules/lib.js', 'needle\n')
		self._write('bin.dat', 'needle\x00\n')
		self._searches = []
	def tearDown(self):
		for search in self._searches:
			search.stop()
		self._tmp.cleanup()
	def test_near_files_come_first(self):
		hits = self._search('needle')
		self.assertEqual(
			[('top.txt', 1), (join('a', 'b', 'deep.txt'), 2)],
			[(hit.rel_path, hit.line_number) for hit in hits]
		)
		self.assertEqual(join(self.root, 'top.txt'), hits[0].path)
		self.assertEqual('the needle is here', hits[0].text)
		self.assertEqual(
			'needle', ''.join(hits[0].text[i] for i in hits[0].highlight)
		)
	def test_skips_excluded_folders_binary_and_oversized_files(self):
		self._write('small.txt', 'needle\n')
		with patch('core.textviewer_io.MAX_VIEW_BYTES', 10):
			rel_paths = [hit.rel_path for hit in self._search('needle')]
		# node_modules is excluded, bin.dat is binary, the rest are > 10 bytes
		self.assertEqual(['small.txt'], rel_paths)
	def test_stops_at_the_result_limit(self):
		self._write('many.txt', 'needle\n' * 10)
		with patch('core.content_search.RESULT_LIMIT', 3):
			self.assertEqual(3, len(self._search('needle')))
	def test_new_query_replaces_old_hits(self):
		search = self._start()
		self._wait_for(search, 'needle')
		hits = self._wait_for(search, 'first')
		self.assertEqual(
			[(join('a', 'b', 'deep.txt'), 1)],
			[(hit.rel_path, hit.line_number) for hit in hits]
		)
	def test_files_read_counts_files_and_resets_for_a_new_query(self):
		search = self._start()
		self._wait_for(search, 'needle')
		self.assertGreater(search.files_read, 0)

		started = Event()
		release = Event()
		finished = Event()
		from core import content_search
		read_searchable = content_search.read_searchable
		def hold_read(path):
			started.set()
			release.wait(_WAIT_SECONDS)
			return read_searchable(path)
		with patch('core.content_search.read_searchable', side_effect=hold_read):
			search.set_refresh(finished.set)
			search.search('first')
			self.assertTrue(started.wait(_WAIT_SECONDS))
			self.assertEqual(0, search.files_read)
			release.set()
			self.assertTrue(finished.wait(_WAIT_SECONDS))
		self.assertGreater(search.files_read, 0)
	def test_refreshes_while_files_without_hits_are_read(self):
		search = self._start()
		self._wait_for(search, 'needle')
		counts_before_done = []
		finished = Event()
		def record():
			if search.done:
				finished.set()
			else:
				counts_before_done.append(search.files_read)
		search.set_refresh(record)
		with patch('core.index_scan.REFRESH_INTERVAL_SECONDS', 0):
			search.search('nothing-matches-this')
			self.assertTrue(finished.wait(_WAIT_SECONDS))
		self.assertTrue(any(counts_before_done))
	def test_same_query_does_not_restart(self):
		search = self._start()
		self._wait_for(search, 'needle')
		with patch('core.content_search.read_searchable') as read:
			search.search('needle')
			search.search('NEEDLE ')
			self.assertEqual(2, len(search.snapshot()))
		read.assert_not_called()
	def test_empty_query_has_no_hits(self):
		search = self._start()
		self._wait_for(search, 'needle')
		search.search('  ')
		self.assertEqual([], search.snapshot())
	def test_stop_ends_the_thread(self):
		search = self._start()
		search.stop()
		search._thread.join(_WAIT_SECONDS)
		self.assertFalse(search._thread.is_alive())
	def _search(self, query):
		return self._wait_for(self._start(), query)
	def _start(self):
		index = FileMentionIndex(self.root, frozenset({'node_modules'}))
		index.start()
		search = ContentSearch(index)
		self._searches.append(search)
		self._searches.append(index)
		return search
	def _wait_for(self, search, query):
		done = Event()
		search.set_refresh(done.set)
		search.search(query)
		while not search.done:
			self.assertTrue(done.wait(_WAIT_SECONDS), 'search did not finish')
			done.clear()
		return search.snapshot()
	def _write(self, rel_path, text):
		path = join(self.root, *rel_path.split('/'))
		os.makedirs(os.path.dirname(path), exist_ok=True)
		with open(path, 'w', encoding='utf-8', newline='') as f:
			f.write(text)
