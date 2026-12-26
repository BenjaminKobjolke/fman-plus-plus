from collections import Counter
from core.content_search import ContentSearch, find_lines, read_searchable, \
	snippet
from core.file_mention_index import FileMentionIndex
from core.textviewer_io import SNIFF_BYTES
from os.path import join
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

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
	def test_skips_ascii_only_pdf(self):
		path = self._write('a.pdf', b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>')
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
	def test_document_search_is_off_by_default(self):
		self._write_document()
		self.assertEqual([], self._search('quarterly revenue'))
	def test_document_hits_have_no_line_number(self):
		self._write_document()
		search = self._start(documents=True)
		hit, = self._wait_for(search, 'revenue quarterly')
		self.assertEqual('report.DOCX', hit.rel_path)
		self.assertIsNone(hit.line_number)
		self.assertEqual('Quarterly revenue', hit.text)
		self.assertEqual(
			'Quarterlyrevenue', ''.join(hit.text[i] for i in hit.highlight)
		)
	def test_reuses_document_text_for_the_next_query(self):
		self._write('report.pdf', '%PDF-1.4\n')
		search = self._start(documents=True)
		with patch(
			'core.content_search.document_lines',
			return_value=iter(('quarterly', 'revenue')),
		) as extract:
			self.assertEqual([], self._wait_for(search, 'quarterly revenue'))
			hit, = self._wait_for(search, 'revenue')
			self.assertEqual('revenue', hit.text)
		extract.assert_called_once_with(join(self.root, 'report.pdf'))
	def test_new_query_abandons_extraction_without_caching_it(self):
		self._write('report.pdf', '%PDF-1.4\n')
		search = self._start(documents=True)
		started = Event()
		release = Event()
		continued = Event()

		def extract(_path):
			if started.is_set():
				yield 'fresh text'
				return
			yield 'partial text'
			started.set()
			release.wait(_WAIT_SECONDS)
			yield 'stale text'
			continued.set()

		with patch('core.content_search.document_lines', side_effect=extract) as read:
			search.search('partial')
			try:
				self.assertTrue(started.wait(_WAIT_SECONDS))
				search.search('fresh')
			finally:
				release.set()
			hit, = self._wait_for(search, 'fresh')
			self.assertEqual('fresh text', hit.text)
			self.assertEqual([], self._wait_for(search, 'partial'))
		self.assertFalse(continued.is_set())
		self.assertEqual(2, read.call_count)
	def test_cache_budget_keeps_searching_uncached_document_text(self):
		self._write('large.pdf', '%PDF-1.4\n')
		with (
			patch('core.content_search.DOCUMENT_CACHE_MAX_CHARS', 10),
			patch(
				'core.content_search.document_lines',
				side_effect=lambda _path: iter(('prefix', 'large\nmatch')),
			) as extract,
		):
			search = self._start(documents=True)
			hit, = self._wait_for(search, 'large match')
			self.assertEqual('large\nmatch', hit.text)
			hit, = self._wait_for(search, 'match')
			self.assertEqual('large\nmatch', hit.text)
		self.assertEqual(2, extract.call_count)
	def test_cache_budget_is_shared_across_documents(self):
		self._write('a.pdf', '%PDF-1.4\n')
		self._write('b.pdf', '%PDF-1.4\n')
		with (
			patch('core.content_search.DOCUMENT_CACHE_MAX_CHARS', 12),
			patch(
				'core.content_search.document_lines',
				side_effect=lambda _path: iter(('two terms',)),
			) as extract,
		):
			search = self._start(documents=True)
			self.assertEqual(2, len(self._wait_for(search, 'two')))
			self.assertEqual(2, len(self._wait_for(search, 'terms')))
		counts = Counter(call.args[0] for call in extract.call_args_list)
		self.assertCountEqual([1, 2], counts.values())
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
	def _start(self, **options):
		index = FileMentionIndex(self.root, frozenset({'node_modules'}))
		search = ContentSearch(index, **options)
		self._searches.append(search)
		self._searches.append(index)
		index.start()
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
	def _write_document(self):
		with ZipFile(join(self.root, 'report.DOCX'), 'w') as archive:
			archive.writestr(
				'word/document.xml',
				'<w:document xmlns:w="urn:word"><w:body>'
				'<w:p><w:r><w:t>Quarterly revenue</w:t></w:r></w:p>'
				'</w:body></w:document>',
			)
