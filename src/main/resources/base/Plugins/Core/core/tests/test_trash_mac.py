"""Trashing on macOS through NSFileManager, and restoring for Undo."""
from fman import PLATFORM
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

import os

if PLATFORM == 'Mac':
	from core import trash_mac


@skipUnless(PLATFORM == 'Mac', 'NSFileManager is macOS only')
class TrashMacTest(TestCase):
	def setUp(self):
		self._dir = TemporaryDirectory()
		self.path = os.path.join(self._dir.name, 'trash-mac-test.txt')
		with open(self.path, 'w') as f:
			f.write('content')

	def tearDown(self):
		entry = trash_mac.find_entry(self.path)
		if entry is not None and os.path.lexists(entry.data_path):
			os.remove(entry.data_path)
		self._dir.cleanup()

	def test_trash_then_restore_brings_the_file_back(self):
		trash_mac.move_to_trash(self.path)
		self.assertFalse(os.path.lexists(self.path))
		entry = trash_mac.find_entry('file://' + self.path)
		self.assertTrue(os.path.exists(entry.data_path))
		trash_mac.restore_entry(entry)
		with open(self.path) as f:
			self.assertEqual('content', f.read())
		self.assertIsNone(trash_mac.find_entry(self.path))

	def test_restore_refuses_to_replace_a_new_file(self):
		trash_mac.move_to_trash(self.path)
		with open(self.path, 'w') as f:
			f.write('new')
		entry = trash_mac.find_entry(self.path)
		with self.assertRaises(FileExistsError):
			trash_mac.restore_entry(entry)
		with open(self.path) as f:
			self.assertEqual('new', f.read())

	def test_restore_reports_an_emptied_trash(self):
		trash_mac.move_to_trash(self.path)
		entry = trash_mac.find_entry(self.path)
		os.remove(entry.data_path)
		with self.assertRaises(FileNotFoundError):
			trash_mac.restore_entry(entry)

	def test_trashing_a_missing_file_raises_instead_of_passing_silently(self):
		missing = os.path.join(self._dir.name, 'missing.txt')
		with self.assertRaises(OSError):
			trash_mac.move_to_trash(missing)

	def test_unknown_path_has_no_entry(self):
		self.assertIsNone(trash_mac.find_entry('/no/such/file.txt'))
