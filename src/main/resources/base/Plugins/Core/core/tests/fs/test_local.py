from collections import namedtuple
from fman import PLATFORM
from fman.url import join, as_url, splitscheme, as_os_path
from core import LocalFileSystem
from core.fs.local.transfers import COPY_BUFFER_SIZE
from pathlib import Path
from stat import S_IWRITE, S_ISLNK
from tempfile import TemporaryDirectory
from unittest import TestCase, skipIf
from unittest.mock import patch

import os

class LocalFileSystemTest(TestCase):
	@skipIf(PLATFORM != 'Windows', 'Skip Windows-only test')
	def test_makedirs_unavailable_drive_or_share(self):
		for path, drive in (
			('Q:/missing/new', 'Q:'),
			('//server/share/missing/new', r'\\server\share'),
		):
			with self.subTest(path=path), \
					patch('core.fs.local.os.path.isdir', return_value=False) as isdir, \
					patch.object(self._fs, 'mkdir') as mkdir:
				with self.assertRaises(FileNotFoundError) as raised:
					self._fs.makedirs(path)
				self.assertEqual(drive, raised.exception.filename)
				isdir.assert_called_once_with(drive + '\\')
				mkdir.assert_not_called()

	@skipIf(PLATFORM != 'Windows', 'Skip Windows-only test')
	def test_resolve_unc_server_defers_to_network(self):
		self.assertEqual('network://SERVER', self._fs.resolve('//SERVER'))

	def test_mkdir_root(self):
		with self.assertRaises(FileExistsError):
			self._fs.mkdir('C:' if PLATFORM == 'Windows' else '/')
	def test_iterdir_nonexistent(self):
		root = 'C:/' if PLATFORM == 'Windows' else '/'
		path = root + 'nonexistent'
		with self.assertRaises(FileNotFoundError):
			next(iter(self._fs.iterdir(path)))
	def test_listing_version_follows_files_added_by_other_programs(self):
		with TemporaryDirectory() as tmp_dir:
			path = _urlpath(tmp_dir)
			# An old time, so that the file system's clock steps don't matter:
			os.utime(tmp_dir, (1, 1))
			self._fs.stat(path) # Must not be answered from the cache below.
			before = self._fs.get_listing_version(path)
			self.assertEqual(before, self._fs.get_listing_version(path))
			Path(tmp_dir, 'download.zip').touch()
			self.assertNotEqual(before, self._fs.get_listing_version(path))
	def test_iterdir_populates_stat_cache(self):
		with TemporaryDirectory() as tmp_dir:
			file = Path(tmp_dir, 'file.txt')
			file.write_text('contents')
			subfolder = Path(tmp_dir, 'subfolder')
			subfolder.mkdir()
			parent_path = _urlpath(tmp_dir)
			self.assertCountEqual(
				['file.txt', 'subfolder'], self._fs.iterdir(parent_path)
			)
			file_path = _urlpath(file)
			subfolder_path = _urlpath(subfolder)
			self.assertIsNotNone(self._fs.cache.get(file_path, 'stat'))
			self.assertIsNotNone(self._fs.cache.get(subfolder_path, 'stat'))
			self.assertEqual(os.stat(file).st_size, self._fs.size_bytes(file_path))
			self.assertTrue(self._fs.is_dir(subfolder_path))
	def test_iterdir_stat_failure_uses_lazy_fallback(self):
		with TemporaryDirectory() as tmp_dir:
			broken_link = Path(tmp_dir, 'broken-link')
			try:
				broken_link.symlink_to('missing-target')
			except (NotImplementedError, OSError) as exc:
				self.skipTest('Cannot create a symlink: %s' % exc)
			parent_path = _urlpath(tmp_dir)
			self.assertEqual(['broken-link'], self._fs.iterdir(parent_path))
			link_path = _urlpath(broken_link)
			self.assertTrue(S_ISLNK(self._fs.stat(link_path).st_mode))
	def test_iterdir_metadata_reads_reuse_cached_stats(self):
		with TemporaryDirectory() as tmp_dir:
			file = Path(tmp_dir, 'file.txt')
			file.write_text('contents')
			subfolder = Path(tmp_dir, 'subfolder')
			subfolder.mkdir()
			parent_path = _urlpath(tmp_dir)
			children = self._fs.iterdir(parent_path)
			with patch.object(self._fs, '_os_stat', side_effect=AssertionError(
				'cached listing metadata must not fall back to os.stat'
			)) as os_stat:
				for child in children:
					path = Path(tmp_dir, child)
					child_path = _urlpath(path)
					stat = os.stat(path)
					self.assertEqual(stat.st_size, self._fs.size_bytes(child_path))
					# datetime keeps microseconds only, so compare at that precision.
					self.assertAlmostEqual(
						stat.st_mtime,
						self._fs.modified_datetime(child_path).timestamp(),
						places=5
					)
					self._fs.created_datetime(child_path)
					self.assertEqual(path.is_dir(), self._fs.is_dir(child_path))
				os_stat.assert_not_called()
	def test_iterdir_root_cache_paths(self):
		roots = ['C:'] if PLATFORM == 'Windows' else ['/']
		class Entry:
			name = 'child'
			def stat(self):
				return os.stat(__file__)
		for root in roots:
			with self.subTest(root=root), patch(
				'core.fs.local.os.scandir'
			) as scandir:
				scandir.return_value.__enter__.return_value = [Entry()]
				self.assertEqual(['child'], self._fs.iterdir(root))
				child_path = root.rstrip('/') + '/child'
				self.assertIsNotNone(
					self._fs.cache.get(child_path, 'stat')
				)
	def test_empty_path_does_not_exist(self):
		self.assertFalse(self._fs.exists(''))
	def test_relative_paths(self):
		subdir_name = 'subdir'
		with TemporaryCwd() as tmp_dir:
			Path(tmp_dir, subdir_name).mkdir()
			self.assertFalse(self._fs.exists(subdir_name))
			with self.assertRaises(FileNotFoundError):
				list(self._fs.iterdir(subdir_name))
			with self.assertRaises(FileNotFoundError):
				self._fs.is_dir(subdir_name)
			with self.assertRaises(FileNotFoundError):
				self._fs.stat(subdir_name)
			with self.assertRaises(FileNotFoundError):
				self._fs.size_bytes(subdir_name)
			with self.assertRaises(FileNotFoundError):
				self._fs.modified_datetime(subdir_name)
			with self.assertRaises(ValueError):
				self._fs.touch('test.txt')
			with self.assertRaises(ValueError):
				self._fs.mkdir('other_dir')
			src_url = join(as_url(tmp_dir), subdir_name)
			dst_url = as_url('dir2')
			with self.assertRaises(ValueError):
				self._fs.move(src_url, dst_url)
			with self.assertRaises(ValueError):
				self._fs.prepare_move(src_url, dst_url)
			with self.assertRaises(ValueError):
				self._fs.copy(src_url, dst_url)
			with self.assertRaises(ValueError):
				self._fs.prepare_copy(src_url, dst_url)
			with self.assertRaises(FileNotFoundError):
				self._fs.move_to_trash(subdir_name)
			with self.assertRaises(FileNotFoundError):
				list(self._fs.prepare_trash(subdir_name))
			with self.assertRaises(FileNotFoundError):
				self._fs.delete(subdir_name)
			file_name = 'test.txt'
			Path(tmp_dir, file_name).touch()
			with self.assertRaises(FileNotFoundError):
				self._fs.delete(file_name)
			with self.assertRaises(FileNotFoundError):
				self._fs.resolve(subdir_name)
	@skipIf(PLATFORM != 'Windows', 'Skip Windows-only test')
	def test_isabs_windows(self):
		self.assertTrue(self._fs._isabs(r'\\host'))
		self.assertTrue(self._fs._isabs(r'\\host\share'))
		self.assertTrue(self._fs._isabs(r'\\host\share\subfolder'))
		self.assertFalse(self._fs._isabs('dir'))
		self.assertFalse(self._fs._isabs(r'dir\subdir'))
	def test_stat_nonexistent_symlink(self):
		with TemporaryDirectory() as tmp_dir:
			path = Path(tmp_dir, 'symlink')
			path.symlink_to('nonexistent')
			self._fs.stat(_urlpath(path))
	def test_samefile(self):
		this = _urlpath(__file__)
		pardir = _urlpath(Path(__file__).parent)
		init = pardir + '/__init__.py'
		self.assertTrue(self._fs.samefile(this, this))
		self.assertTrue(self._fs.samefile(pardir, pardir))
		self.assertTrue(self._fs.samefile(init, init))
		self.assertFalse(self._fs.samefile(this, pardir))
		self.assertFalse(self._fs.samefile(this, init))
		self.assertFalse(self._fs.samefile(pardir, init))
	def test_samefile_gdrive_file_stream(self):
		with TemporaryDirectory() as tmp_dir:
			a = Path(tmp_dir, 'a')
			a.mkdir()
			b = Path(tmp_dir, 'b')
			b.mkdir()
			a_path = _urlpath(a)
			b_path = _urlpath(b)
			self._fs.cache.put(a_path, 'stat', fake_statresult(0, 0))
			self._fs.cache.put(b_path, 'stat', fake_statresult(0, 0))
			self.assertFalse(self._fs.samefile(a_path, b_path))
	def test_samefile_after_listing(self):
		with TemporaryDirectory() as tmp_dir:
			a = Path(tmp_dir, 'a')
			a.touch()
			b = Path(tmp_dir, 'b')
			b.touch()
			self._fs.iterdir(_urlpath(tmp_dir))
			a_path = _urlpath(a)
			b_path = _urlpath(b)
			self.assertTrue(self._fs.samefile(a_path, a_path))
			self.assertFalse(self._fs.samefile(a_path, b_path))
	def test_delete_readonly_file(self):
		with TemporaryDirectory() as tmp_dir:
			path = Path(tmp_dir, 'file')
			path.touch()
			path.chmod(path.stat().st_mode ^ S_IWRITE)
			self._fs.delete(_urlpath(path))
	@skipIf(PLATFORM != 'Windows', 'Skip Windows-only test')
	def test_delete_trailing_space_folder_keeps_its_sibling(self):
		with TemporaryDirectory() as tmp_dir:
			for name in ('foo', 'foo  '):
				folder = Path(as_os_path(join(as_url(tmp_dir), name)))
				folder.mkdir()
				(folder / 'file.txt').touch()
			self._fs.delete(_urlpath(tmp_dir) + '/foo  ')
			self.assertEqual(['foo'], os.listdir(tmp_dir))
			self.assertTrue(Path(tmp_dir, 'foo', 'file.txt').exists())
	def test_delete_symlink_to_directory(self):
		with TemporaryDirectory() as tmp_dir:
			a = Path(tmp_dir, 'a')
			a.mkdir()
			b = Path(tmp_dir, 'b')
			b.symlink_to(a)
			self._fs.delete(_urlpath(b))
			self.assertFalse(b.exists(), 'Failed to delete symlink to folder')
	def test_copy_file(self):
		self._test_transfer_file(self._fs.copy, deletes_src=False)
	def test_copy_overwrite_notifies_directory_model(self):
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			src.write_text('new contents')
			dst = Path(tmp_dir, 'dst')
			dst.write_text('old contents')
			with patch.object(self._fs, 'notify_file_added') as notify:
				self._fs.copy(as_url(src), as_url(dst))
			notify.assert_called_once_with(_urlpath(dst))
	def test_open_binary_file_for_reading_and_writing(self):
		with TemporaryDirectory() as tmp_dir:
			path = Path(tmp_dir, 'streamed.bin')
			with self._fs.open(_urlpath(path), 'wb') as stream:
				stream.write(b'\x00binary contents\xff')
			with self._fs.open(_urlpath(path), 'rb') as stream:
				self.assertEqual(b'\x00binary contents\xff', stream.read())
	def test_open_directory_raises_directory_error(self):
		with TemporaryDirectory() as tmp_dir:
			with self.assertRaises((IsADirectoryError, PermissionError)):
				self._fs.open(_urlpath(Path(tmp_dir)), 'rb')
	def test_open_missing_file_raises_file_not_found(self):
		with TemporaryDirectory() as tmp_dir:
			with self.assertRaises(FileNotFoundError):
				self._fs.open(_urlpath(Path(tmp_dir, 'missing')), 'rb')
	def test_failed_copy_removes_partial_target_and_temporary_file(self):
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			src.write_bytes(b'x' * (COPY_BUFFER_SIZE + 1))
			dst = Path(tmp_dir, 'dst')
			partial = Path(str(dst) + '.fman-partial')
			real_open = open
			with patch('builtins.open', side_effect=_fail_after_first_write(real_open)):
				with self.assertRaises(OSError):
					self._fs.copy(as_url(src), as_url(dst))
			self.assertFalse(dst.exists())
			self.assertFalse(partial.exists())
	def test_failed_replacement_preserves_old_target(self):
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			src.write_bytes(b'x' * (COPY_BUFFER_SIZE + 1))
			dst = Path(tmp_dir, 'dst')
			dst.write_bytes(b'old contents')
			partial = Path(str(dst) + '.fman-partial')
			real_open = open
			with patch('builtins.open', side_effect=_fail_after_first_write(real_open)):
				with self.assertRaises(OSError):
					self._fs.copy(as_url(src), as_url(dst))
			self.assertEqual(b'old contents', dst.read_bytes())
			self.assertFalse(partial.exists())
	def test_successful_copy_removes_temporary_file(self):
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			src.write_bytes(b'contents')
			dst = Path(tmp_dir, 'dst')
			self._fs.copy(as_url(src), as_url(dst))
			self.assertEqual(b'contents', dst.read_bytes())
			self.assertFalse(Path(str(dst) + '.fman-partial').exists())
	def test_move_file(self):
		self._test_transfer_file(self._fs.move, deletes_src=True)
	def test_prepare_move_uses_real_source_device_after_listing(self):
		with TemporaryDirectory() as tmp_dir:
			src_parent = Path(tmp_dir, 'src')
			src_parent.mkdir()
			src = src_parent / 'file.txt'
			src.write_text('contents')
			dst_parent = Path(tmp_dir, 'dst')
			dst_parent.mkdir()
			self._fs.iterdir(_urlpath(src_parent))
			src_url = as_url(src)
			dst_url = as_url(dst_parent / src.name)
			tasks = list(self._fs.prepare_move(src_url, dst_url))
			self.assertEqual(1, len(tasks))
			self.assertEqual((src_url, dst_url), tasks[0].moved_urls)
	def test_prepare_move_uses_real_destination_device_after_listing(self):
		with TemporaryDirectory() as tmp_dir:
			src_parent = Path(tmp_dir, 'src')
			src_parent.mkdir()
			src = src_parent / 'file.txt'
			src.write_text('contents')
			dst_grandparent = Path(tmp_dir, 'destination')
			dst_grandparent.mkdir()
			dst_parent = dst_grandparent / 'dst'
			dst_parent.mkdir()
			self._fs.iterdir(_urlpath(dst_grandparent))
			src_url = as_url(src)
			dst_url = as_url(dst_parent / src.name)
			tasks = list(self._fs.prepare_move(src_url, dst_url))
			self.assertEqual(1, len(tasks))
			self.assertEqual((src_url, dst_url), tasks[0].moved_urls)
	def _test_transfer_file(self, transfer_fn, deletes_src):
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			f_contents = '1234'
			src.write_text(f_contents)
			dst = Path(tmp_dir, 'dst')
			transfer_fn(as_url(src), as_url(dst))
			self.assertTrue(dst.exists())
			self.assertEqual(f_contents, dst.read_text())
			if deletes_src:
				self.assertFalse(src.exists())
	def test_copy_directory(self):
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			src.mkdir()
			self._create_test_directory_structure(src)
			dst = Path(tmp_dir, 'dst')
			self._fs.copy(as_url(src), as_url(dst))
			self.assertEqual(
				self._jsonify_directory(src), self._jsonify_directory(dst)
			)
	@skipIf(PLATFORM != 'Windows', 'Skip Windows-only test')
	def test_long_path_directory_operations(self):
		with TemporaryDirectory() as tmp_dir:
			root_url = as_url(tmp_dir)
			source_url = join(root_url, 'source')
			Path(as_os_path(source_url)).mkdir()
			current_url = source_url
			segments = []
			for index in range(5):
				name = 'level_%d_%s' % (index, 'x' * 40)
				segments.append(name)
				current_url = join(current_url, name)
				Path(as_os_path(current_url)).mkdir()
			file_url = join(current_url, 'payload.txt')
			Path(as_os_path(file_url)).write_text('long path contents')
			file_path = splitscheme(file_url)[1]
			self.assertGreater(len(as_os_path(file_url)), 260)
			self.assertTrue(self._fs.exists(file_path))
			self.assertGreater(self._fs.stat(file_path).st_size, 0)
			self.assertIn(Path(as_os_path(file_url)).name, self._fs.iterdir(
				splitscheme(current_url)[1]
			))
			with self._fs.open(file_path, 'rb') as stream:
				self.assertEqual(b'long path contents', stream.read())

			copy_url = join(root_url, 'copy')
			self._fs.copy(source_url, copy_url)
			copied_file_url = join(copy_url, *segments, 'payload.txt')
			with self._fs.open(splitscheme(copied_file_url)[1], 'rb') as stream:
				self.assertEqual(b'long path contents', stream.read())
			moved_url = join(root_url, 'moved')
			self._fs.move(copy_url, moved_url)
			self.assertTrue(self._fs.exists(splitscheme(moved_url)[1]))
			self.assertFalse(self._fs.exists(splitscheme(copy_url)[1]))
	def test_move_directory(self, use_rename=True):
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			src.mkdir()
			self._create_test_directory_structure(src)
			src_contents = self._jsonify_directory(src)
			dst = Path(tmp_dir, 'dst')
			for task in self._fs._prepare_move(
				as_url(src), as_url(dst), use_rename=use_rename
			):
				task()
			self.assertFalse(src.exists())
			self.assertEqual(src_contents, self._jsonify_directory(dst))
	def test_move_directory_without_rename(self):
		self.test_move_directory(use_rename=False)
	def _create_test_directory_structure(self, parent_dir):
		file_1 = parent_dir / 'file.txt'
		file_txt_contents = '12345'
		file_1.write_text(file_txt_contents)
		empty_dir = parent_dir / 'empty'
		empty_dir.mkdir()
		dir_ = parent_dir / 'dir'
		dir_.mkdir()
		file_2 = dir_ / 'file2.txt'
		file_2_contents = '6789'
		file_2.write_text(file_2_contents)
		subdir = dir_ / 'subdir'
		subdir.mkdir()
		file_3 = subdir / 'file_3.txt'
		file_3_contents = 'Hello!'
		file_3.write_text(file_3_contents)
		file_4 = subdir / 'file_4.txt'
		file_4_contents = 'Hello 2!'
		file_4.write_text(file_4_contents)
	def _jsonify_directory(self, dir_):
		result = {}
		for f in dir_.iterdir():
			result[f.name] = \
				self._jsonify_directory(f) if f.is_dir() else f.read_bytes()
		return result
	def test_prepare_move_fails_cleanly(self):
		"""
		Consider moving a file from src to dst. When src and dst are on the same
		drive (as indicated by stat().st_dev having the same value), then a
		simple os.rename(src, dst) suffices to "move" the file.

		On the other hand, if src and dst are not on the same device, then
		LocalFileSystem (LFS) needs to 1) copy src to dst and 2) delete src.

		This test checks that 2) is only performed if 1) was successful, and
		thus that no data loss occurs. It does this by forcing LFS to use the
		copy-move (and not the rename) implementation. Then, it makes 1) fail by
		forcing the atomic replacement to raise PermissionError.
		"""
		with TemporaryDirectory() as tmp_dir:
			src = Path(tmp_dir, 'src')
			# Need to give src some contents. Otherwise, the write to dst goes
			# through without raising a PermissionError.
			src.write_text('some_contents')
			src_url = as_url(src)
			dst_dir = Path(tmp_dir, 'dst_dir')
			dst_dir.mkdir()
			dst = dst_dir / 'dst'
			dst.touch()
			with patch(
				'core.fs.local.transfers.os.replace',
				side_effect=PermissionError(13, 'permission denied')
			):
				with self.assertRaises(PermissionError):
					for task in self._fs._prepare_move(
						src_url, as_url(dst), use_rename=False
					):
						task()
			self.assertTrue(
				src.exists(),
				'LocalFileSystem deleted the source file even though '
				'copying it to the destination failed. This can lead to '
				'data loss!'
			)
	def test_move_across_devices(self):
		with TemporaryDirectory() as tmp_dir:
			src_parent = Path(tmp_dir, 'src_parent')
			src_parent.mkdir()
			src = src_parent / 'src'
			src.mkdir()
			src_file = src / 'file.txt'
			src_file_contents = 'contents'
			src_file.write_text(src_file_contents)
			src_subdir = src / 'subdir'
			src_subdir.mkdir()
			src_subfile = src_subdir / 'subfile.txt'
			src_subfile_contents = '1234'
			src_subfile.write_text(src_subfile_contents)
			dst_parent = Path(tmp_dir, 'dst_parent')
			dst_parent.mkdir()
			dst = dst_parent / src.name
			# Pretend that src_parent and dst_parent are on different devices:
			self._fs.cache.put(
				_urlpath(dst_parent), 'stat', fake_statresult(object(), 1)
			)
			# We don't want to just call `self._fs.move(...)` here, for the
			# following reason: The bug which this test case prevents initially
			# occurred because `_prepare_move(...)` returned these tasks:
			#  1) Create `dst`
			#  2) Move `src_file` into `dst`
			#  3) Delete `src`
			# When returning 2), the implementation checks whether `src_file`
			# and `dst_file` are on the same device. But! At this point, `dst`
			# (and thus `dst_file`) do not yet exist. So this raised a
			# FileNotFoundError.
			# If we did just call `.move(...)`, then 2) would be computed
			# *after* `dst` was created in 1), thus not triggering the error.
			# Hence we use list(...) to force 2) to be computed before 1) runs:
			tasks = list(self._fs.prepare_move(as_url(src), as_url(dst)))
			for task in tasks:
				task()
			self.assertFalse(src.exists())
			self.assertTrue(dst.exists())
			dst_file_contents = (dst / src_file.name).read_text()
			self.assertEqual(src_file_contents, dst_file_contents)
			dst_subfile = dst / 'subdir' / 'subfile.txt'
			dst_subfile_contents = dst_subfile.read_text()
			self.assertEqual(src_subfile_contents, dst_subfile_contents)
	def setUp(self):
		super().setUp()
		self._fs = LocalFileSystem()

class TemporaryCwd:
	def __init__(self):
		self._cwd_before = None
		self._tmp_dir = None
	def __enter__(self):
		self._cwd_before = os.getcwd()
		self._tmp_dir = TemporaryDirectory()
		tmp_dir_path = self._tmp_dir.name
		os.chdir(tmp_dir_path)
		return tmp_dir_path
	def __exit__(self, *_):
		os.chdir(self._cwd_before)
		self._tmp_dir.cleanup()

fake_statresult = namedtuple('fake_statresult', ('st_dev', 'st_ino'))

def _fail_after_first_write(real_open):
	class FailingFile:
		def __init__(self, file):
			self._file = file
			self._writes = 0
		def __enter__(self):
			return self
		def __exit__(self, *args):
			return self._file.__exit__(*args)
		def __getattr__(self, name):
			return getattr(self._file, name)
		def write(self, data):
			self._writes += 1
			if self._writes > 1:
				raise OSError('simulated mid-copy failure')
			return self._file.write(data)

	def open_file(path, mode='r', *args, **kwargs):
		file = real_open(path, mode, *args, **kwargs)
		if mode == 'wb':
			return FailingFile(file)
		return file
	return open_file

def _urlpath(file_path):
	return splitscheme(as_url(file_path))[1]
