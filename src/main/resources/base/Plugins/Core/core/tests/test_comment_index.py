from core.comment_index import CommentIndex
from core.file_mention_index import FileMentionIndex
from os.path import join
from tempfile import TemporaryDirectory
from unittest import TestCase

import os

class CommentIndexTest(TestCase):
	def setUp(self):
		self._tmp = TemporaryDirectory()
		self.root = self._tmp.name
		for rel_dir in ('sub', 'skip', 'plain'):
			os.mkdir(join(self.root, rel_dir))
		for rel_file in (
			'a.txt', 'two words.txt', 'none.txt', 'sub/deep.md',
			'skip/hidden.md', 'plain/x.md'
		):
			with open(join(self.root, *rel_file.split('/')), 'w'):
				pass
		self._write('descript.ion', (
			b'a.txt #export draft\r\n"two words.txt" first\\nsecond\x04\xc3\x82\r\n'
			b'sub folder note\r\nmissing.txt gone'
		))
		self._write('sub/descript.ion', b'deep.md #export')
		self._write('skip/descript.ion', b'hidden.md #export')
	def tearDown(self):
		self._tmp.cleanup()
	def test_lists_only_commented_entries_with_their_comment(self):
		entries = {e.rel_path: e for e in self._walk(CommentIndex)}
		self.assertEqual(
			{'a.txt', 'two words.txt', 'sub', join('sub', 'deep.md')},
			set(entries)
		)
		self.assertEqual('#export draft', entries['a.txt'].comment)
		self.assertEqual('first\nsecond', entries['two words.txt'].comment)
		self.assertTrue(entries['sub'].is_dir)
		self.assertFalse(entries['a.txt'].is_dir)
		deep = entries[join('sub', 'deep.md')]
		self.assertEqual(join(self.root, 'sub', 'deep.md'), deep.path)
		self.assertEqual('#export', deep.comment)
	def test_skips_excluded_folders(self):
		rel_paths = {e.rel_path for e in self._walk(CommentIndex)}
		self.assertNotIn(join('skip', 'hidden.md'), rel_paths)
	def test_file_mention_index_still_lists_every_entry(self):
		rel_paths = {e.rel_path for e in self._walk(FileMentionIndex)}
		self.assertIn('none.txt', rel_paths)
		self.assertIn(join('plain', 'x.md'), rel_paths)
		self.assertIn('descript.ion', rel_paths)
	def _walk(self, index_class):
		index = index_class(self.root, frozenset({'skip'}))
		index._run()
		return index.snapshot()
	def _write(self, rel_path, data):
		with open(join(self.root, *rel_path.split('/')), 'wb') as file:
			file.write(data)
