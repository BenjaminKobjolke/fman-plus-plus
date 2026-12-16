import os
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

from core.file_index_db import FileIndexDb, normalize_validate


class FileIndexDbTest(TestCase):
	def setUp(self):
		self._tmp = TemporaryDirectory()
		self.path = os.path.join(self._tmp.name, 'Local', 'file_index.sqlite3')
		self.now = 100
		self.db = FileIndexDb(self.path, lambda: self.now)

	def tearDown(self):
		connection = getattr(self.db._connections, 'connection', None)
		if connection is not None:
			connection.close()
		self._tmp.cleanup()

	def test_prune_removes_only_folders_unused_before_cutoff(self):
		self.db.put_listing('recent', 1, [('recent.txt', False)], 90)
		self.db.put_listing('old', 2, [('old.txt', False)], 70)
		self.db.commit()

		self.db.prune(80)

		self.assertIsNotNone(self.db.get_folder('recent'))
		self.assertIsNone(self.db.get_folder('old'))

	def test_corrupt_database_is_recreated(self):
		os.makedirs(os.path.dirname(self.path))
		with open(self.path, 'wb') as db_file:
			db_file.write(b'not a sqlite database')
		self.db.get_folder('root')

		self.db.put_listing('root', 1, [('file.txt', False)], 10)
		self.db.commit()
		self.assertEqual([('file.txt', False)], self.db.get_folder('root').entries)

	def test_wrong_user_version_is_recreated(self):
		os.makedirs(os.path.dirname(self.path))
		connection = sqlite3.connect(self.path)
		try:
			connection.execute('PRAGMA user_version = 99')
		finally:
			connection.close()
		self.db.put_listing('root', 1, [('file.txt', False)], 10)
		self.db.commit()

		self.assertEqual([('file.txt', False)], self.db.get_folder('root').entries)
		connection = sqlite3.connect(self.path)
		try:
			self.assertEqual(1, connection.execute('PRAGMA user_version').fetchone()[0])
		finally:
			connection.close()

	def test_clear_empties_folders_and_entries(self):
		self.db.put_listing('root', 1, [('file.txt', False)], 10)
		self.db.commit()

		self.db.clear()

		connection = sqlite3.connect(self.path)
		try:
			for table in ('folders', 'entries'):
				count = connection.execute(f'SELECT COUNT(*) FROM {table}')
				self.assertEqual(0, count.fetchone()[0])
		finally:
			connection.close()

	def test_get_folder_returns_listing_metadata(self):
		entries = [('sub', True), ('file.txt', False)]
		self.db.put_listing('root/../root', 42, entries, 50)
		self.db.commit()

		self.assertEqual(
			(42, 50, [('file.txt', False), ('sub', True)]),
			tuple(self.db.get_folder('root'))
		)

	def test_normalize_validate_defaults_unknown_values_to_background(self):
		self.assertEqual('walk', normalize_validate('walk'))
		self.assertEqual('background', normalize_validate('background'))
		self.assertEqual('background', normalize_validate('unknown'))
