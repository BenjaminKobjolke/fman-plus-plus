"""Trashing on macOS through NSFileManager, and restoring for Undo."""
from fman import PLATFORM
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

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

	def test_missing_file_is_file_not_found(self):
		# Deletion skips these silently, as on Windows.
		with self.assertRaises(FileNotFoundError):
			trash_mac.move_to_trash(os.path.join(self._dir.name, 'gone.txt'))

	def test_no_permission_is_permission_error(self):
		locked = os.path.join(self._dir.name, 'locked')
		os.mkdir(locked)
		inner = os.path.join(locked, 'f.txt')
		open(inner, 'w').close()
		os.chmod(locked, 0o555)
		try:
			with self.assertRaises(PermissionError):
				trash_mac.move_to_trash(inner)
		finally:
			os.chmod(locked, 0o755)

	def test_not_found_for_an_existing_file_is_not_skipped(self):
		# macOS reports some accented names on FAT32 volumes as missing.
		# FileNotFoundError would make fman skip the file without a word.
		class Error:
			def domain(self): return 'NSCocoaErrorDomain'
			def code(self): return 4
			def localizedDescription(self): return 'The file doesn’t exist.'
		class Manager:
			def trashItemAtURL_resultingItemURL_error_(self, *_):
				return False, None, Error()
		with patch('core.trash_mac._get_file_manager', return_value=Manager()):
			with self.assertRaises(OSError) as context:
				trash_mac.move_to_trash(self.path)
		self.assertNotIsInstance(context.exception, FileNotFoundError)
		self.assertIn('Delete permanently', context.exception.strerror)

	def test_message_has_no_trailing_period(self):
		# fman adds its own after the message.
		try:
			trash_mac.move_to_trash(os.path.join(self._dir.name, 'gone.txt'))
		except FileNotFoundError as error:
			self.assertFalse(error.strerror.endswith('.'))

	def test_unknown_path_has_no_entry(self):
		self.assertIsNone(trash_mac.find_entry('/no/such/file.txt'))
