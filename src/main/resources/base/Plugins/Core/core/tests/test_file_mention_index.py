from core.file_mention_index import FileMentionIndex
from core.file_index_db import FileIndexDb, FileIndexOptions
from itertools import count
from os.path import join
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch

import os

_SCANDIR = 'core.file_mention_index.os.scandir'
_STAT = 'core.file_mention_index.os.stat'

def _rel_paths(index):
	return {entry.rel_path for entry in index.snapshot()}

class FileMentionIndexTest(TestCase):
	def setUp(self):
		self._tmp = TemporaryDirectory()
		self._db_tmp = TemporaryDirectory()
		self.root = self._tmp.name
		self.now = 1000
		self.db = FileIndexDb(
			join(self._db_tmp.name, 'index.sqlite3'), clock=lambda: self.now
		)
		# a/ is listed before z.md, so a depth-first walk would put a/deep/
		# entries ahead of z.md; level by level must not.
		for rel_dir in ('a/deep/deeper', 'b', '.git/objects'):
			os.makedirs(join(self.root, *rel_dir.split('/')))
		for rel_file in ('z.md', 'a/one.md', 'a/deep/two.md', '.git/HEAD'):
			with open(join(self.root, *rel_file.split('/')), 'w'):
				pass
	def tearDown(self):
		connection = getattr(self.db._connections, 'connection', None)
		if connection is not None:
			connection.close()
		self._db_tmp.cleanup()
		self._tmp.cleanup()
	def test_lists_each_level_before_the_next(self):
		depths = [
			entry.rel_path.count(os.sep)
			for entry in self._walk(frozenset({'.git'}))
		]
		self.assertEqual(sorted(depths), depths)
	def test_does_not_enter_excluded_folders(self):
		rel_paths = {e.rel_path for e in self._walk(frozenset({'.git'}))}
		self.assertNotIn('.git', rel_paths)
		self.assertNotIn(join('.git', 'HEAD'), rel_paths)
		self.assertIn(join('a', 'deep', 'two.md'), rel_paths)
	def test_marks_folders(self):
		entries = {e.rel_path: e for e in self._walk(frozenset())}
		self.assertTrue(entries['a'].is_dir)
		self.assertFalse(entries['z.md'].is_dir)
		self.assertEqual(join(self.root, 'z.md'), entries['z.md'].path)
	def test_stop_ends_the_walk(self):
		index = FileMentionIndex(self.root, frozenset())
		index.stop()
		index._run()
		self.assertEqual([], index.snapshot())
		self.assertTrue(index.done)
	def test_refreshes_when_the_walk_ends(self):
		index = FileMentionIndex(self.root, frozenset())
		calls = []
		index.set_refresh(lambda: calls.append(1))
		self.assertFalse(index.done)
		index._run()
		self.assertTrue(index.done)
		self.assertTrue(calls)
	def test_constructor_cap_truncates(self):
		index = FileMentionIndex(self.root, frozenset(), max_entries=2)
		index._run()
		self.assertTrue(index.truncated)
		self.assertEqual(2, index.count())
	def test_stops_at_the_entry_cap(self):
		with patch('core.file_mention_index.MAX_ENTRIES', 2):
			self.assertEqual(2, len(self._walk(frozenset())))
	def test_reports_count_and_whether_the_cap_was_reached(self):
		index = FileMentionIndex(self.root, frozenset())
		index._run()
		self.assertEqual(len(index.snapshot()), index.count())
		self.assertFalse(index.truncated)

		with patch('core.file_mention_index.MAX_ENTRIES', 2):
			limited_index = FileMentionIndex(self.root, frozenset())
			limited_index._run()
		self.assertEqual(2, limited_index.count())
		self.assertTrue(limited_index.truncated)
	def test_first_walk_stores_folders_and_recent_walk_touches_no_disk(self):
		index = self._walk_with_db(self.root)
		self.assertEqual({self.root, join(self.root, 'a'), join(self.root, 'a', 'deep'),
			join(self.root, 'a', 'deep', 'deeper'), join(self.root, 'b'),
			join(self.root, '.git'), join(self.root, '.git', 'objects')},
			self._stored_paths())
		self.assertEqual(10, len(index.snapshot()))
		with patch(_SCANDIR, side_effect=AssertionError('scandir')):
			with patch(_STAT, side_effect=AssertionError('stat')):
				self._walk_with_db(self.root)
	def test_expired_listing_stats_folder_and_updates_checked_time(self):
		self._walk_with_db(self.root)
		self.now += 301
		with patch(_STAT, wraps=os.stat) as stat:
			self._walk_with_db(self.root)
		self.assertGreater(stat.call_count, 0)
		self.assertEqual(self.now, self.db.get_folder(self.root).checked_at)
	def test_changed_listing_is_replaced_and_deleted_folder_row_is_removed(self):
		self._walk_with_db(self.root)
		new_path = join(self.root, 'new.md')
		with open(new_path, 'w'):
			pass
		self.now += 301
		self.assertIn('new.md', _rel_paths(self._walk_with_db(self.root)))
		os.remove(new_path)
		self.now += 301
		self.assertNotIn('new.md', _rel_paths(self._walk_with_db(self.root)))
		removed = join(self.root, 'b')
		import shutil
		shutil.rmtree(removed)
		self.now += 301
		self._walk_with_db(self.root)
		self.assertIsNone(self.db.get_folder(removed))
	def test_stopped_walk_keeps_stored_folders_for_the_next_walk(self):
		index = FileMentionIndex(self.root, frozenset(), db=self.db,
			options=FileIndexOptions('walk', 300, 30))
		original = index._list_folder
		def stop_after_root(folder):
			listing = original(folder)
			if folder == self.root:
				index.stop()
			return listing
		with patch.object(index, '_list_folder', side_effect=stop_after_root):
			index._run()
		self.assertIsNotNone(self.db.get_folder(self.root))
		self.now += 1
		with patch(_SCANDIR, wraps=os.scandir) as scandir:
			self._walk_with_db(self.root)
		self.assertNotIn(self.root, [call.args[0] for call in scandir.call_args_list])
	def test_cached_subfolder_is_reused_when_walking_root(self):
		sub = join(self.root, 'a')
		self._walk_with_db(sub)
		self.now += 1
		with patch(_SCANDIR, wraps=os.scandir) as scandir:
			with patch(_STAT, wraps=os.stat) as stat:
				self._walk_with_db(self.root)
		self.assertNotIn(sub, [call.args[0] for call in scandir.call_args_list])
		self.assertNotIn(sub, [call.args[0] for call in stat.call_args_list])
	def test_cached_root_subfolder_is_reused_as_walk_root(self):
		self._walk_with_db(self.root)
		sub = join(self.root, 'a')
		self.now += 1
		with patch(_SCANDIR, side_effect=AssertionError('scandir')):
			with patch(_STAT, side_effect=AssertionError('stat')):
				self._walk_with_db(sub)
	def test_exclusions_are_applied_after_loading_unfiltered_listing(self):
		self._walk_with_db(self.root, frozenset())
		entries = self._walk_with_db(self.root, frozenset({'a'})).snapshot()
		self.assertNotIn('a', {entry.rel_path for entry in entries})
		stored = self.db.get_folder(self.root).entries
		self.assertTrue(
			any(name == 'a' and is_dir for name, is_dir in stored)
		)
	def test_without_database_still_lists_entries(self):
		index = FileMentionIndex(self.root, frozenset())
		index._run()
		self.assertIn('z.md', {entry.rel_path for entry in index.snapshot()})
	def test_slow_walk_without_database_does_not_flush(self):
		index = FileMentionIndex(self.root, frozenset())
		# Every clock read is a second later, so each folder hits the 0.5 s flush.
		with patch('core.file_mention_index.monotonic', side_effect=count(0, 1)):
			index._walk()
		self.assertIn(join('a', 'deep', 'two.md'), _rel_paths(index))
	def test_zero_prune_age_does_not_prune(self):
		with patch.object(self.db, 'prune') as prune:
			self._walk_with_db(self.root, options=FileIndexOptions('walk', 300, 0))
		prune.assert_not_called()
		self.assertIsNotNone(self.db.get_folder(self.root))
	def test_background_run_publishes_cached_entries_while_checking(self):
		self._walk_with_db(self.root)
		index = FileMentionIndex(self.root, frozenset(), db=self.db,
			options=FileIndexOptions('background', 300, 30))
		walk_started = Event()
		finish_walk = Event()
		original_walk = index._walk
		def pause_walk():
			walk_started.set()
			finish_walk.wait(2)
			try:
				original_walk()
			finally:
				self.db._connections.connection.close()
		index._walk = pause_walk
		thread = Thread(target=index._run)
		thread.start()
		self.assertTrue(walk_started.wait(2))
		self.assertTrue(index.checking)
		self.assertGreater(index.count(), 0)
		finish_walk.set()
		thread.join(2)
		self.assertFalse(thread.is_alive())
		self.assertFalse(index.checking)
	def test_changed_cached_listing_replaces_group_and_bumps_version(self):
		self._walk_with_db(self.root)
		index = FileMentionIndex(self.root, frozenset(), db=self.db,
			options=FileIndexOptions('background', 0, 0))
		index._publish_stored_entries()
		before = index.version
		new_path = join(self.root, 'new.md')
		with open(new_path, 'w'):
			pass
		self.now += 301
		index._walk()
		self.assertGreater(index.version, before)
		self.assertIn('new.md', {entry.rel_path for entry in index.snapshot()})
	def test_prunes_at_most_once_after_completed_walks(self):
		with patch('core.file_mention_index._pruned', False):
			with patch.object(self.db, 'prune', wraps=self.db.prune) as prune:
				self._walk_with_db(self.root)
				self._walk_with_db(self.root)
		self.assertEqual(1, prune.call_count)
	def _walk(self, excluded):
		index = FileMentionIndex(self.root, excluded)
		index._run()
		return index.snapshot()
	def _walk_with_db(self, root, excluded=frozenset(), options=None):
		index = FileMentionIndex(root, excluded, db=self.db,
			options=options or FileIndexOptions('walk', 300, 30))
		index._run()
		return index
	def _stored_paths(self):
		connection = self.db._connection()
		return {row[0] for row in connection.execute('SELECT path FROM folders')}
