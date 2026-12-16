"""Persistent folder listings used by the @ and # quicksearch indexes."""
from collections import namedtuple
from threading import Lock, local
from time import time

import os
import sqlite3


StoredFolder = namedtuple('StoredFolder', ('mtime_ns', 'checked_at', 'entries'))
FileIndexOptions = namedtuple(
	'FileIndexOptions', ('validate', 'check_seconds', 'max_age_days')
)

SCHEMA_VERSION = 1


def normalize_validate(value):
	return 'walk' if value == 'walk' else 'background'


class FileIndexDb:
	def __init__(self, path, clock=time):
		self._path = path
		self._clock = clock
		self._connections = local()
		self._initialization_lock = Lock()

	def _connection(self):
		connection = getattr(self._connections, 'connection', None)
		if connection is not None:
			return connection
		with self._initialization_lock:
			connection = getattr(self._connections, 'connection', None)
			if connection is None:
				connection = self._open_connection()
				self._connections.connection = connection
		return connection

	def _open_connection(self):
		parent = os.path.dirname(self._path)
		if parent:
			os.makedirs(parent, exist_ok=True)
		was_present = os.path.exists(self._path)
		connection = None
		try:
			connection = self._connect()
			version = connection.execute('PRAGMA user_version').fetchone()[0]
			if version != SCHEMA_VERSION and was_present:
				connection.close()
				self._remove_database_files()
				connection = self._connect()
			self._create_schema(connection)
			return connection
		except sqlite3.DatabaseError:
			if connection is not None:
				connection.close()
			self._remove_database_files()
			connection = self._connect()
			self._create_schema(connection)
			return connection

	def _connect(self):
		connection = sqlite3.connect(self._path, timeout=5)
		try:
			connection.execute('PRAGMA busy_timeout = 5000')
			connection.execute('PRAGMA foreign_keys = ON')
			connection.execute('PRAGMA journal_mode = WAL')
			return connection
		except sqlite3.DatabaseError:
			connection.close()
			raise

	def _create_schema(self, connection):
		connection.execute(
			'''CREATE TABLE IF NOT EXISTS folders (
				id INTEGER PRIMARY KEY,
				path_key TEXT UNIQUE NOT NULL,
				path TEXT NOT NULL,
				mtime_ns INTEGER,
				checked_at REAL,
				used_at REAL
			)'''
		)
		connection.execute(
			'''CREATE TABLE IF NOT EXISTS entries (
				folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
				name TEXT NOT NULL,
				is_dir INTEGER NOT NULL,
				PRIMARY KEY (folder_id, name)
			) WITHOUT ROWID'''
		)
		connection.execute('PRAGMA user_version = 1')
		connection.commit()

	def _remove_database_files(self):
		for path in (self._path, self._path + '-wal', self._path + '-shm'):
			try:
				os.remove(path)
			except FileNotFoundError:
				pass

	@staticmethod
	def _path_key(path):
		return os.path.normcase(os.path.normpath(path))

	def get_folder(self, path):
		connection = self._connection()
		row = connection.execute(
			'SELECT id, mtime_ns, checked_at FROM folders WHERE path_key = ?',
			(self._path_key(path),)
		).fetchone()
		if row is None:
			return None
		folder_id, mtime_ns, checked_at = row
		entries = connection.execute(
			'SELECT name, is_dir FROM entries WHERE folder_id = ? ORDER BY name',
			(folder_id,)
		).fetchall()
		return StoredFolder(mtime_ns, checked_at, entries)

	def put_listing(self, path, mtime_ns, entries, now=None):
		now = self._clock() if now is None else now
		connection = self._connection()
		key = self._path_key(path)
		connection.execute(
			'''INSERT INTO folders (path_key, path, mtime_ns, checked_at, used_at)
				VALUES (?, ?, ?, ?, ?)
				ON CONFLICT(path_key) DO UPDATE SET
				path = excluded.path,
				mtime_ns = excluded.mtime_ns,
				checked_at = excluded.checked_at,
				used_at = excluded.used_at''',
			(key, path, mtime_ns, now, now)
		)
		folder_id = connection.execute(
			'SELECT id FROM folders WHERE path_key = ?', (key,)
		).fetchone()[0]
		connection.execute('DELETE FROM entries WHERE folder_id = ?', (folder_id,))
		connection.executemany(
			'INSERT INTO entries (folder_id, name, is_dir) VALUES (?, ?, ?)',
			[(folder_id, name, int(is_dir)) for name, is_dir in entries]
		)

	def touch_checked(self, path, now=None):
		now = self._clock() if now is None else now
		self._connection().execute(
			'UPDATE folders SET checked_at = ? WHERE path_key = ?',
			(now, self._path_key(path))
		)

	def touch_used(self, paths, now=None):
		now = self._clock() if now is None else now
		self._connection().executemany(
			'UPDATE folders SET used_at = ? WHERE path_key = ?',
			[(now, self._path_key(path)) for path in paths]
		)

	def delete_folder(self, path):
		self._connection().execute(
			'DELETE FROM folders WHERE path_key = ?', (self._path_key(path),)
		)

	def prune(self, older_than):
		self._connection().execute(
			'DELETE FROM folders WHERE used_at < ?', (older_than,)
		)

	def clear(self):
		connection = self._connection()
		connection.execute('DELETE FROM folders')
		connection.commit()
		connection.execute('VACUUM')

	def commit(self):
		self._connection().commit()
