from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fman.fs import FileSystem, cached
from fman import Task, fs as fs_api
from fman.impl.plugins.mother_fs import MotherFileSystem, CachedIterator
from fman_unittest.impl.model import StubFileSystem
from threading import Thread, Lock, Event
from time import sleep
from unittest import TestCase
from unittest.mock import patch

class MotherFileSystemTest(TestCase):
	def test_default_batch_copy_prepares_each_single_copy(self):
		fs = BatchCopyMoveFileSystem()
		mother_fs = self._create_mother_fs(fs)
		transfers = [('batch://a', 'batch://copy-a'),
			('batch://b', 'batch://copy-b')]

		tasks = mother_fs.prepare_copy_batch(transfers)
		self.assertEqual(
			['Copying a', 'Copying b'], [task.get_title() for task in tasks]
		)
		for task in tasks:
			task()

		self.assertEqual(transfers, fs.copies)

	def test_default_batch_move_prepares_each_single_move(self):
		fs = BatchCopyMoveFileSystem()
		mother_fs = self._create_mother_fs(fs)
		transfers = [('batch://a', 'batch://move-a'),
			('batch://b', 'batch://move-b')]

		tasks = mother_fs.prepare_move_batch(transfers)
		self.assertEqual(['Moving a', 'Moving b'], [task.get_title() for task in tasks])
		for task in tasks:
			task()

		self.assertEqual(transfers, fs.moves)

	def test_batch_copy_routes_through_source_filesystem_batch_hook(self):
		fs = BatchRoutingFileSystem('batchsrc')
		mother_fs = self._create_mother_fs(fs)
		transfers = [('batchsrc://a', 'batchsrc://copy-a'),
			('batchsrc://b', 'batchsrc://copy-b')]

		tasks = mother_fs.prepare_copy_batch(transfers)

		self.assertEqual([transfers], fs.copy_batches)
		self.assertEqual(['batch copy'], [task.get_title() for task in tasks])

	def test_batch_move_routes_through_source_filesystem_batch_hook(self):
		fs = BatchRoutingFileSystem('batchsrc')
		mother_fs = self._create_mother_fs(fs)
		transfers = [('batchsrc://a', 'batchsrc://move-a'),
			('batchsrc://b', 'batchsrc://move-b')]

		tasks = mother_fs.prepare_move_batch(transfers)

		self.assertEqual([transfers], fs.move_batches)
		self.assertEqual(['batch move'], [task.get_title() for task in tasks])

	def test_batch_copy_falls_back_to_destination_batch_hook(self):
		source = RejectingBatchFileSystem('batchsrc')
		destination = BatchRoutingFileSystem('batchdst')
		mother_fs = self._create_mother_fs(source)
		mother_fs.add_child(destination.scheme, destination)
		transfers = [('batchsrc://a', 'batchdst://copy-a'),
			('batchsrc://b', 'batchdst://copy-b')]

		tasks = mother_fs.prepare_copy_batch(transfers)

		self.assertEqual([transfers], destination.copy_batches)
		self.assertEqual(1, source.copy_batch_calls)
		self.assertEqual(['batch copy'], [task.get_title() for task in tasks])

	def test_batch_copy_streams_when_both_filesystems_decline(self):
		source = RejectingBatchFileSystem('batchsrc')
		destination = RejectingBatchFileSystem('batchdst')
		mother_fs = self._create_mother_fs(source)
		mother_fs.add_child(destination.scheme, destination)
		transfers = [('batchsrc://a', 'batchdst://copy-a'),
			('batchsrc://b', 'batchdst://copy-b')]
		stream_task = Task('stream copy')

		with patch('fman.impl.plugins.mother_fs.can_stream', return_value=True), \
			patch('fman.impl.plugins.mother_fs.prepare_stream_copy',
				return_value=[stream_task]) as prepare_stream_copy:
			tasks = mother_fs.prepare_copy_batch(transfers)

		self.assertEqual(
			transfers,
			[call.args[1:] for call in prepare_stream_copy.call_args_list]
		)
		self.assertEqual([stream_task, stream_task], tasks)

	def test_column_overrides_prefer_folder_then_scheme_then_filesystem(self):
		fs = StubFileSystem({}, ('core.Name', 'core.Size'))
		mother_fs = self._create_mother_fs(fs)
		name = object()
		size = object()
		modified = object()
		mother_fs.register_column('core.Name', name)
		mother_fs.register_column('core.Size', size)
		mother_fs.register_column('core.Modified', modified)
		self.assertEqual((name, size), mother_fs.get_columns('stub://a'))
		mother_fs.set_default_columns('stub://', ('core.Name', 'core.Modified'))
		self.assertEqual((name, modified), mother_fs.get_columns('stub://a'))
		mother_fs.set_columns('stub://a', ('core.Name',))
		self.assertEqual((name,), mother_fs.get_columns('stub://a'))
		self.assertEqual((name, modified), mother_fs.get_columns('stub://b'))
	def test_column_resets_reveal_the_next_layer(self):
		mother_fs = self._mother_fs_with_columns()
		mother_fs.set_default_columns('stub://', ('core.Name',))
		mother_fs.set_columns('stub://a', ('core.Name', 'core.Modified'))
		mother_fs.reset_columns('stub://a')
		self.assertEqual(('core.Name',), self._column_names(
			mother_fs.get_columns('stub://a')))
		mother_fs.reset_default_columns('stub://')
		self.assertEqual(('core.Name', 'core.Size'), self._column_names(
			mother_fs.get_columns('stub://a')))
	def test_column_setters_validate_registered_names(self):
		mother_fs = self._mother_fs_with_columns()
		with self.assertRaisesRegex(ValueError, 'plugin.Missing'):
			mother_fs.set_default_columns('stub://', ('plugin.Missing',))
		with self.assertRaisesRegex(ValueError, 'plugin.Missing'):
			mother_fs.set_columns('stub://a', ('plugin.Missing',))
	def test_column_set_changes_are_forwarded(self):
		mother_fs = self._mother_fs_with_columns()
		changes = []
		mother_fs.columns_changed.add_callback(changes.append)
		mother_fs.set_default_columns('stub://', ('core.Name',))
		mother_fs.set_columns('stub://a', ('core.Name',))
		mother_fs.reset_columns('stub://a')
		mother_fs.reset_default_columns('stub://')
		self.assertEqual(['stub://', 'stub://a', 'stub://a', 'stub://'], changes)
	def test_public_column_functions_delegate_to_mother_fs(self):
		mother_fs = self._mother_fs_with_columns()
		with patch.object(fs_api, '_get_mother_fs', return_value=mother_fs):
			fs_api.set_default_columns('stub://', ('core.Name',))
			fs_api.reset_default_columns('stub://')
			fs_api.set_columns('stub://a', ('core.Name',))
			fs_api.reset_columns('stub://a')
			self.assertEqual(
				('core.Name', 'core.Size'),
				self._column_names(fs_api.get_columns('stub://a'))
			)
	def _mother_fs_with_columns(self):
		mother_fs = self._create_mother_fs(
			StubFileSystem({}, ('core.Name', 'core.Size'))
		)
		for name in ('core.Name', 'core.Size', 'core.Modified'):
			mother_fs.register_column(name, name)
		return mother_fs
	def _column_names(self, columns):
		return tuple(columns)
	def test_default_prepare_trash_moves_to_trash(self):
		fs = TrashOnlyFileSystem()
		mother_fs = self._create_mother_fs(fs)
		tasks = mother_fs.prepare_trash('trash://a/b')
		self.assertEqual(1, len(tasks))
		self.assertEqual('Deleting b', tasks[0].get_title())
		tasks[0]()
		self.assertEqual(['a/b'], fs.trashed)
		self.assertEqual([], fs.deleted)
	def test_default_prepare_trash_requires_move_to_trash(self):
		mother_fs = self._create_mother_fs(StubFileSystem({'a': {}}))
		with self.assertRaises(NotImplementedError):
			mother_fs.prepare_trash('stub://a')
	def test_exists(self):
		fs = StubFileSystem({
			'a': {}
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertTrue(mother_fs.exists('stub://a'))
		self.assertFalse(mother_fs.exists('stub://b'))
		mother_fs.touch('stub://b')
		self.assertTrue(mother_fs.exists('stub://b'))
	def test_delete_removes_from_pardir_cache(self):
		fs = StubFileSystem({
			'a': {
				'is_dir': True, 'files': ['b']
			},
			'a/b': {}
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertEqual(['b'], list(mother_fs.iterdir('stub://a')))
		mother_fs.delete('stub://a/b')
		self.assertEqual([], list(mother_fs.iterdir('stub://a')))
		self.assertFalse(mother_fs.exists('stub://a/b'))
	def test_delete_removes_children(self):
		fs = StubFileSystem({
			'': {'is_dir': True, 'files': ['a']},
			'a': {
				'is_dir': True, 'files': ['b']
			},
			'a/b': {}
		})
		mother_fs = self._create_mother_fs(fs)
		# Put in cache:
		mother_fs.is_dir('stub://a/b')
		mother_fs.delete('stub://a')
		self.assertFalse(mother_fs.exists('stub://a/b'))
	def test_move_updates_pardir(self):
		fs = StubFileSystem({
			'a': { 'is_dir': True , 'files': ['b']},
			'a/b': {},
			'c': { 'is_dir': True }
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertEqual(['b'], list(mother_fs.iterdir('stub://a')))
		self.assertEqual([], list(mother_fs.iterdir('stub://c')))
		mother_fs.move('stub://a/b', 'stub://c/b')
		self.assertEqual([], list(mother_fs.iterdir('stub://a')))
		self.assertEqual(['b'], list(mother_fs.iterdir('stub://c')))
	def test_move_over_existing_clears_dest_cache(self):
		"""
		#_on_file_removed(...) clears the removed path's cache, but
		#_on_file_added(...) used to only add the name to the parent's
		iterdir. So overwriting a file - LocalFileSystem#_rename(...) uses
		Path.replace(), which destroys the destination without notifying -
		left the *old* file's size, mtime and icon in the cache.
		"""
		fs = StubFileSystem({
			'a': { 'is_dir': True, 'files': ['b', 'c'] },
			'a/b': { 'size': 1 },
			'a/c': { 'size': 2 }
		})
		mother_fs = self._create_mother_fs(fs)
		# Put a/c's size in the cache:
		self.assertEqual(2, mother_fs.query('stub://a/c', 'size_bytes'))
		mother_fs.move('stub://a/b', 'stub://a/c')
		self.assertEqual(1, mother_fs.query('stub://a/c', 'size_bytes'))
	def test_move_over_existing_does_not_duplicate_pardir_cache(self):
		fs = StubFileSystem({
			'a': { 'is_dir': True, 'files': ['b', 'c'] },
			'a/b': {},
			'a/c': {}
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertEqual(['b', 'c'], list(mother_fs.iterdir('stub://a')))
		mother_fs.move('stub://a/b', 'stub://a/c')
		self.assertEqual(['c'], list(mother_fs.iterdir('stub://a')))
	def test_get_listing_version(self):
		fs = StubFileSystem({'a': {'is_dir': True}})
		mother_fs = self._create_mother_fs(fs)
		self.assertIsNone(mother_fs.get_listing_version('stub://a'))
		fs.get_listing_version = {'a': 3}.get
		self.assertEqual(3, mother_fs.get_listing_version('stub://a'))
	def test_add_existing_file_does_not_drain_lazy_pardir_cache(self):
		fs = LazyFileSystem({'a': ['b', 'c']})
		mother_fs = self._create_mother_fs(fs)
		self.assertIsInstance(mother_fs.iterdir('lazy://a'), CachedIterator)
		mother_fs.notify_file_added('lazy://a/b')
		self.assertEqual(0, fs.num_yielded)
		self.assertEqual(
			Counter(['b', 'c']), Counter(mother_fs.iterdir('lazy://a'))
		)
	def test_touch(self):
		fs = StubFileSystem({
			'a': { 'is_dir': True }
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertEqual([], list(mother_fs.iterdir('stub://a')))
		mother_fs.touch('stub://a/b')
		self.assertEqual(['b'], list(mother_fs.iterdir('stub://a')))
	def test_mkdir(self):
		fs = StubFileSystem({
			'a': { 'is_dir': True }
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertEqual([], list(mother_fs.iterdir('stub://a')))
		mother_fs.mkdir('stub://a/b')
		self.assertEqual(['b'], list(mother_fs.iterdir('stub://a')))
	def test_no_concurrent_is_dir_queries(self):
		fs = FileSystemCountingIsdirCalls()
		mother_fs = self._create_mother_fs(fs)
		def _new_thread():
			return Thread(target=mother_fs.is_dir, args=('fscic://test',))
		t1, t2 = _new_thread(), _new_thread()
		t1.start()
		t2.start()
		t1.join()
		t2.join()
		self.assertEqual(1, fs.num_is_dir_calls)
	def test_permission_error(self):
		fs = FileSystemRaisingError()
		mother_fs = self._create_mother_fs(fs)
		# Put 'foo' in cache:
		mother_fs.is_dir('fsre://foo')
		with self.assertRaises(PermissionError):
			mother_fs.iterdir('fsre://foo')
	def test_is_dir_file(self):
		fs = StubFileSystem({
			'a': {}
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertFalse(mother_fs.is_dir('stub://a'))
	def test_is_dir_nonexistent(self):
		fs = StubFileSystem({})
		mother_fs = self._create_mother_fs(fs)
		url = 'stub://non-existent'
		with self.assertRaises(FileNotFoundError):
			mother_fs.is_dir(url)
		self.assertFalse(mother_fs.exists(url))
		mother_fs.mkdir(url)
		self.assertTrue(mother_fs.is_dir(url))
	def test_remove_child(self):
		fs = StubFileSystem({
			'a': {'is_dir': True}
		})
		mother_fs = self._create_mother_fs(fs)
		self.assertTrue(mother_fs.is_dir('stub://a'))
		mother_fs.remove_child(fs.scheme)
		mother_fs.add_child(fs.scheme, StubFileSystem({}))
		with self.assertRaises(FileNotFoundError):
			mother_fs.is_dir('stub://a')
	def test_mkdir_triggers_file_added(self):
		mother_fs = self._create_mother_fs(StubFileSystem({}))
		url = 'stub://test'
		with self.assertRaises(FileNotFoundError):
			# This should not put `url` in cache:
			mother_fs.is_dir(url)
		files_added = []
		def on_file_added(url_):
			files_added.append(url_)
		mother_fs.file_added.add_callback(on_file_added)
		mother_fs.mkdir(url)
		self.assertEqual([url], files_added)
	def test_relative_paths(self):
		mother_fs = self._create_mother_fs(StubFileSystem({
			'a': {'is_dir': True},
			'a/b': {'is_dir': True}
		}))
		self.assertTrue(mother_fs.is_dir('stub://a/b/..'))
		mother_fs.move('stub://a', 'stub://b')
		with self.assertRaises(FileNotFoundError):
			mother_fs.is_dir('stub://a/b/..')
		mother_fs.touch('stub://a/../c')
		self.assertTrue(mother_fs.exists('stub://c'))
		mother_fs.mkdir('stub://a/../dir')
		self.assertTrue(mother_fs.is_dir('stub://a/../dir'))
		self.assertTrue(mother_fs.is_dir('stub://dir'))
		mother_fs.move('stub://a/b', 'stub://a/../b')
		self.assertTrue(mother_fs.exists('stub://b'))
	def test_parallel_transfers_default_to_one(self):
		mother_fs = self._create_mother_fs(StubFileSystem({}))
		self.assertEqual(
			1, mother_fs.get_parallel_transfers('stub://a', 'stub://b')
		)
	def test_parallel_transfers_take_either_side(self):
		mother_fs = self._create_mother_fs(StubFileSystem({}))
		mother_fs.add_child(ParallelFileSystem.scheme, ParallelFileSystem())
		self.assertEqual(
			3, mother_fs.get_parallel_transfers('stub://a', 'par://b')
		)
		self.assertEqual(
			3, mother_fs.get_parallel_transfers('par://a', 'stub://b')
		)
	def test_parallel_deletes_default_to_one(self):
		mother_fs = self._create_mother_fs(StubFileSystem({}))
		self.assertEqual(1, mother_fs.get_parallel_deletes('stub://a'))
	def test_parallel_deletes_use_the_child_value(self):
		mother_fs = self._create_mother_fs(ParallelFileSystem())
		self.assertEqual(3, mother_fs.get_parallel_deletes('par://a'))
	def test_connection_count_defaults_to_none(self):
		mother_fs = self._create_mother_fs(StubFileSystem({}))
		self.assertIsNone(mother_fs.get_connection_count('stub://a'))
	def test_connection_count_gets_the_path(self):
		fs = CountingFileSystem()
		mother_fs = self._create_mother_fs(fs)
		self.assertEqual(4, mother_fs.get_connection_count('cnt://host/a'))
		self.assertEqual('host/a', fs.path)
	def test_connection_count_error_is_none(self):
		mother_fs = self._create_mother_fs(RaisingConnectionCountFileSystem())
		self.assertIsNone(mother_fs.get_connection_count('raisecc://a'))
	def _create_mother_fs(self, fs):
		result = MotherFileSystem(None)
		result.add_child(fs.scheme, fs)
		return result

class TrashOnlyFileSystem(FileSystem):
	scheme = 'trash://'

	def __init__(self):
		super().__init__()
		self.trashed = []
		self.deleted = []
	def move_to_trash(self, path):
		self.trashed.append(path)
	def delete(self, path):
		self.deleted.append(path)

class BatchCopyMoveFileSystem(FileSystem):
	scheme = 'batch://'

	def __init__(self):
		super().__init__()
		self.copies = []
		self.moves = []

	def copy(self, src_url, dst_url):
		self.copies.append((src_url, dst_url))

	def move(self, src_url, dst_url):
		self.moves.append((src_url, dst_url))

class BatchRoutingFileSystem(FileSystem):
	def __init__(self, scheme):
		super().__init__()
		self.scheme = scheme + '://'
		self.copy_batches = []
		self.move_batches = []

	def prepare_copy_batch(self, transfers):
		self.copy_batches.append(transfers)
		return [Task('batch copy')]

	def prepare_move_batch(self, transfers):
		self.move_batches.append(transfers)
		return [Task('batch move')]

class RejectingBatchFileSystem(FileSystem):
	def __init__(self, scheme):
		super().__init__()
		self.scheme = scheme + '://'
		self.copy_batch_calls = 0

	def prepare_copy_batch(self, transfers):
		self.copy_batch_calls += 1
		raise NotImplementedError()

class FileSystemCountingIsdirCalls(FileSystem):

	scheme = 'fscic://'

	def __init__(self):
		super().__init__()
		self.num_is_dir_calls = 0
		self._num_is_dir_calls_lock = Lock()
	@cached # prevents execution by multiple threads at the same time
	def is_dir(self, _):
		with self._num_is_dir_calls_lock:
			self.num_is_dir_calls += 1
		# Give other threads a chance to run:
		sleep(.1)
		return True

class ParallelFileSystem(FileSystem):

	scheme = 'par://'

	def get_parallel_transfers(self, src_url, dst_url):
		return 3
	def get_parallel_deletes(self, path):
		return 3

class CountingFileSystem(FileSystem):
	scheme = 'cnt://'
	def get_connection_count(self, path):
		self.path = path
		return 4

class RaisingConnectionCountFileSystem(FileSystem):
	scheme = 'raisecc://'
	def get_connection_count(self, path):
		raise RuntimeError(path)

class FileSystemRaisingError(FileSystem):

	scheme = 'fsre://'

	def is_dir(self, path):
		return True
	def iterdir(self, path):
		raise PermissionError(path)

class LazyFileSystem(FileSystem):

	scheme = 'lazy://'

	def __init__(self, dirs):
		super().__init__()
		self._dirs = dirs
		self.num_yielded = 0
	def iterdir(self, path):
		for name in self._dirs[path]:
			self.num_yielded += 1
			yield name

class CachedIteratorTest(TestCase):
	def test_simple(self):
		# For the sake of illustration, see what happens normally:
		iterable = self._generate(1, 2, 3)
		self.assertEqual([1, 2, 3], list(iterable))
		self.assertEqual([], list(iterable))
		# Now compare the above to what happens with CachedIterable:
		iterable = CachedIterator(self._generate(1, 2, 3))
		self.assertEqual([1, 2, 3], list(iterable))
		self.assertEqual([1, 2, 3], list(iterable))
	def test_remove_after_cached(self):
		iterable = CachedIterator(self._generate(1, 2, 3))
		iterator = iter(iterable)
		self.assertEqual(1, next(iterator))
		iterable.remove(1)
		self.assertEqual(2, next(iterator))
		self.assertEqual(3, next(iterator))
		self.assertEqual([2, 3], list(iterable))
	def test_remove_before_cached(self):
		iterable = CachedIterator(self._generate(1, 2, 3))
		iterator = iter(iterable)
		self.assertEqual(1, next(iterator))
		iterable.remove(2)
		self.assertEqual(3, next(iterator))
		with self.assertRaises(StopIteration):
			next(iterator)
		self.assertEqual([1, 3], list(iterable))
	def test_add_before_exhausted(self):
		iterable = CachedIterator(self._generate(1, 2))
		iterator = iter(iterable)
		self.assertEqual(1, next(iterator))
		iterable.append(3)
		# We don't care if the order is [2, 3] or [3, 2] - but there should only
		# be one each:
		self.assertEqual(Counter([2, 3]), Counter(iterator))
		# We don't care about the exact order of [1, 2, 3] but each elt. should
		# only be returned once:
		self.assertEqual(Counter([1, 2, 3]), Counter(iterable))
		self.assertEqual(Counter([1, 2, 3]), Counter(iterable))
	def test_add_after_exhausted(self):
		iterable = CachedIterator(self._generate(1, 2))
		self.assertEqual([1, 2], list(iterable))
		iterable.append(3)
		self.assertEqual([1, 2, 3], list(iterable))
		self.assertEqual([1, 2, 3], list(iterable))
	def test_add_duplicate(self):
		iterable = CachedIterator(self._generate(1, 2))
		iterable.append(2)
		# We don't care about the exact order of [1, 2] but each elt. should
		# only be returned once:
		self.assertEqual(Counter([1, 2]), Counter(iterable))
		self.assertEqual(Counter([1, 2]), Counter(iterable))
	def test_remove_duplicate_added_before_source_is_consumed(self):
		iterable = CachedIterator(self._generate(1, 2))
		iterable.append(2)
		self.assertEqual(Counter([1, 2]), Counter(iterable))
		iterable.remove(2)
		self.assertEqual([1], list(iterable))
	def test_add_duplicate_after_exhausted(self):
		iterable = CachedIterator(self._generate(1, 2))
		self.assertEqual([1, 2], list(iterable))
		iterable.append(2)
		self.assertEqual([1, 2], list(iterable))
	def test_concurrent_read(self):
		items = [1, 2]
		iterable = CachedIterator(self._generate_slowly(*items))
		thread_started = Event()
		executor = ThreadPoolExecutor()
		try:
			future = \
				executor.submit(self._consume, thread_started, iterable)
			try:
				thread_started.wait()
				self.assertEqual(items, list(iterable))
			finally:
				# Wait for the thread to complete and re-raise any exceptions:
				self.assertEqual(items, future.result())
		finally:
			executor.shutdown()
	def test_add_remove(self):
		"""
		Suppose each next(...) call below is in one thread and .remove(...) and
		.append(...) are in another. This test ensures that the next(...) thread
		never receives duplicate values.
		"""
		iterable = CachedIterator(self._generate(1))
		iterator = iter(iterable)
		self.assertEqual(1, next(iterator))
		iterable.remove(1)
		iterable.append(1)
		with self.assertRaises(StopIteration, msg='Should not return 1 again.'):
			next(iterator)
	def test_add_remove_out_of_order(self):
		iterable = CachedIterator(self._generate(1, 2))
		iterator = iter(iterable)
		iterable.remove(2)
		iterable.remove(1)
		with self.assertRaises(StopIteration):
			next(iterator)
	def _generate(self, *args):
		yield from args
	def _generate_slowly(self, *args):
		for arg in args:
			sleep(.1)
			yield arg
	def _consume(self, started, iterable):
		started.set()
		return list(iterable)
