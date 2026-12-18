from collections import namedtuple, deque
from core.fs import archive_password
from core.fs.move_by_copy import MoveByCopy
from core.fs import zip_batch
from core.os_ import is_arch, is_mac
from core.util import filenotfounderror
from datetime import datetime
from fman import PLATFORM, load_json, Task
from fman.fs import FileSystem
from fman.url import as_url, as_os_path, splitscheme, as_human_readable, normalize
from io import UnsupportedOperation, FileIO, BufferedReader, TextIOWrapper
from os.path import join, dirname
from pathlib import PurePosixPath, Path
from subprocess import Popen, PIPE, STDOUT, DEVNULL, CalledProcessError
from tempfile import TemporaryDirectory
from typing import Iterable, List, Tuple

import fman.fs
import os
import os.path
import re
import signal
import sys

# Prevent 'Rename' below from accidentally overwriting core.Rename:
__all__ = ['ZipFileSystem', 'SevenZipFileSystem', 'TarFileSystem']

if is_arch():
	SEVEN_ZIP_BINARY = '/usr/bin/7za'
elif is_mac() and getattr(sys, 'frozen', False):
	SEVEN_ZIP_BINARY = join(dirname(sys.executable), '7zz')
else:
	if PLATFORM == 'Windows':
		binary = '7z.exe'
	else:
		binary = '7zz'
	SEVEN_ZIP_BINARY = join(
		dirname(dirname(dirname(__file__))), 'bin', PLATFORM.lower(), binary
	)
# Upstream name; third-party plugins (e.g. SevenZipTools2) read it.
_7ZIP_BINARY = SEVEN_ZIP_BINARY

class _7ZipFileSystem(FileSystem):
	def __init__(self, fs=fman.fs, suffixes=None):
		if suffixes is None:
			suffixes = self._load_suffixes_from_json()
		super().__init__()
		self._fs = fs
		self._suffixes = suffixes
	def _load_suffixes_from_json(self):
		settings = load_json('Core Settings.json', default={})
		archive_handlers = settings.get('archive_handlers', {})
		return set(
			suffix for suffix, scheme in archive_handlers.items()
			if scheme == self.scheme
		)
	def get_default_columns(self, path):
		return (
			'core.Name', 'core.file_columns.Extension', 'core.Size', 'core.Modified',
			'core.file_columns.Created',
		)
	def resolve(self, path):
		parts, candidates = self._archive_components(path)
		if any(not os.path.isdir('/'.join(parts[:index + 1])) for index in candidates):
			if self._split(path)[1]:
				# Listing cache, not exists(): that starts one 7-Zip per call.
				self._query_info_attr(path, 'is_dir', True)
			elif not self.exists(path):
				raise FileNotFoundError(self.scheme + path)
			return normalize(self.scheme + path)
		return self._fs.resolve(as_url(path))
	def iterdir(self, path):
		path_in_zip = self._split(path)[1]
		already_yielded = set()
		for file_info in self._iter_infos(path):
			candidate = file_info.path
			while candidate:
				candidate_path = PurePosixPath(candidate)
				parent = str(candidate_path.parent)
				if parent == '.':
					parent = ''
				if parent == path_in_zip:
					name = candidate_path.name
					if name not in already_yielded:
						yield name
						already_yielded.add(name)
				candidate = parent
	def is_dir(self, existing_path):
		zip_path, path_in_zip = self._split(existing_path)
		if not path_in_zip:
			if Path(zip_path).exists():
				return True
			raise filenotfounderror(existing_path)
		result = self._query_info_attr(existing_path, 'is_dir', True)
		if result is not None:
			return result
		raise filenotfounderror(existing_path)
	def exists(self, path):
		try:
			zip_path, path_in_zip = self._split(path)
		except FileNotFoundError:
			return False
		if not path_in_zip:
			return Path(zip_path).exists()
		try:
			next(iter(self._iter_infos(path)))
		except (StopIteration, FileNotFoundError):
			return False
		return True
	def copy(self, src_url, dst_url):
		for task in self.prepare_copy(src_url, dst_url):
			task()
	def prepare_copy(self, src_url, dst_url):
		src_scheme, src_path = splitscheme(src_url)
		dst_scheme, dst_path = splitscheme(dst_url)
		if src_scheme == self.scheme and dst_scheme == 'file://':
			zip_path, path_in_zip = self._split(src_path)
			dst_ospath = as_human_readable(dst_url)
			return [Extract(
				self._fs, self._7zip_archive(zip_path), path_in_zip, dst_ospath
			)]
		elif src_scheme == 'file://' and dst_scheme == self.scheme:
			zip_path, path_in_zip = self._split(dst_path)
			src_ospath = as_human_readable(src_url)
			return [
				AddToArchive(self, self._fs, src_ospath, zip_path, path_in_zip)
			]
		elif src_scheme == dst_scheme:
			# Guaranteed by fman's file system implementation:
			assert src_scheme == self.scheme
			src_zip_path, path_in_src_zip = self._split(src_path)
			dst_zip_path, path_in_dst_zip = self._split(dst_path)
			return [CopyBetweenArchives(
				self, self._fs, src_zip_path, path_in_src_zip, dst_zip_path,
				path_in_dst_zip
			)]
		else:
			raise UnsupportedOperation()
	def prepare_copy_batch(self, transfers: Iterable[Tuple[str, str]]) -> List[Task]:
		return zip_batch.prepare_copy_batch(
			self, transfers, Extract, ExtractBatch, super().prepare_copy_batch
		)
	def prepare_move_batch(self, transfers: Iterable[Tuple[str, str]]) -> List[Task]:
		return zip_batch.prepare_move_batch(
			self, transfers, ExtractBatch, super().prepare_move_batch
		)
	def move(self, src_url, dst_url):
		for task in self.prepare_move(src_url, dst_url):
			task()
	def prepare_move(self, src_url, dst_url):
		src_scheme, src_path = splitscheme(src_url)
		dst_scheme, dst_path = splitscheme(dst_url)
		if src_scheme == dst_scheme:
			# Guaranteed by fman's file system implementation:
			assert src_scheme == self.scheme
			src_zip, src_pth_in_zip = self._split(src_path)
			dst_zip, dst_pth_in_zip = self._split(dst_path)
			if src_zip == dst_zip:
				return [Rename(self, src_zip, src_pth_in_zip, dst_pth_in_zip)]
			else:
				copy_tasks = self.prepare_copy(src_url, dst_url)
				return [MoveByCopy(self._fs, src_url, dst_url, copy_tasks)]
		else:
			copy_tasks = self.prepare_copy(src_url, dst_url)
			return [MoveByCopy(self._fs, src_url, dst_url, copy_tasks)]
	def mkdir(self, path):
		if self.exists(path):
			raise FileExistsError(path)
		zip_path, path_in_zip = self._split(path)
		if not path_in_zip:
			self._create_empty_archive(zip_path)
		elif not self.exists(str(PurePosixPath(path).parent)):
			raise filenotfounderror(path)
		else:
			with TemporaryDirectory() as tmp_dir:
				self.copy(as_url(tmp_dir), as_url(path, self.scheme))
	def _create_empty_archive(self, zip_path):
		# Run 7-Zip in an empty temporary directory. Create this directory next
		# to the Zip file to ensure Path.rename(...) works because it's on the
		# same file system.
		with _create_temp_dir_next_to(zip_path) as tmp_dir:
			name = PurePosixPath(zip_path).name
			_run_7zip(['a', name], cwd=tmp_dir)
			Path(tmp_dir, name).rename(zip_path)
		self.notify_file_added(zip_path)
	def delete(self, path):
		if not self.exists(path):
			raise filenotfounderror(path)
		zip_path, path_in_zip = self._split(path)
		with self._preserve_empty_parent(zip_path, path_in_zip):
			_run_7zip(['d', zip_path, path_in_zip])
		self.notify_file_removed(path)
	def prepare_delete(self, path):
		return [Task(
			'Deleting ' + path.rsplit('/', 1)[-1],
			fn=self.delete, args=(path,), size=1
		)]
	def size_bytes(self, path):
		return self._query_info_attr(path, 'size_bytes', None)
	def open(self, path, mode):
		from core.fs.archive_stream import open_entry
		return open_entry(self, path, mode)
	def modified_datetime(self, path):
		return self._query_info_attr(path, 'mtime', None)
	def created_datetime(self, path):
		return self._query_info_attr(path, 'ctime', None)
	def _query_info_attr(self, path, attr, folder_default):
		def compute_value():
			path_in_zip = self._split(path)[1]
			if not path_in_zip:
				return folder_default
			for info in self._iter_infos(path):
				if info.path == path_in_zip:
					return getattr(info, attr)
				return folder_default
		return self.cache.query(path, attr, compute_value)
	def _preserve_empty_parent(self, zip_path, path_in_zip):
		# 7-Zip deletes empty directories that remain after an operation. For
		# instance, when deleting the last file from a directory, or when moving
		# it out of the directory. We don't want this to happen. The present
		# method allows us to preserve the parent directory, even if empty:
		parent = str(PurePosixPath(path_in_zip).parent)
		parent_fullpath = zip_path + '/' + parent
		class CM:
			def __enter__(cm):
				if parent != '.':
					cm._parent_wasdir_before = self.is_dir(parent_fullpath)
				else:
					cm._parent_wasdir_before = False
			def __exit__(cm, exc_type, exc_val, exc_tb):
				if not exc_val:
					if cm._parent_wasdir_before:
						if not self.exists(parent_fullpath):
							self.makedirs(parent_fullpath)
		return CM()
	def _split(self, path):
		"""Split at a whole archive-named component, skipping real folders."""
		parts, candidates = self._archive_components(path)
		if not candidates:
			raise filenotfounderror(self.scheme + path) from None
		index = candidates[0]
		if len(candidates) > 1:
			index = next((candidate for candidate in candidates[:-1]
				if not os.path.isdir('/'.join(parts[:candidate + 1]))), candidates[-1])
		return '/'.join(parts[:index + 1]), '/'.join(parts[index + 1:]).lstrip('/')
	def _archive_components(self, path):
		parts = path.split('/')
		return parts, [index for index, part in enumerate(parts)
			if any(part.lower().endswith(suffix) for suffix in self._suffixes)]
	def _7zip_archive(self, zip_path):
		"""The file 7-Zip reads; subclasses may substitute a decompressed copy."""
		return zip_path
	def _iter_infos(self, path):
		zip_path, path_in_zip = self._split(path)
		self._raise_filenotfounderror_if_not_exists(zip_path)
		args = ['l', '-ba', '-slt', self._7zip_archive(zip_path)]
		if path_in_zip:
			args.append(path_in_zip)
		with _7zip(args, kill=True) as process:
			stdout_lines = process.stdout_lines
			file_info = self._read_file_info(stdout_lines)
			if path_in_zip and not file_info:
				raise filenotfounderror(self.scheme + path)
			while file_info:
				self._put_in_cache(zip_path, file_info)
				yield file_info
				file_info = self._read_file_info(stdout_lines)
	def _raise_filenotfounderror_if_not_exists(self, zip_path):
		os.stat(zip_path)
	def _read_file_info(self, stdout):
		path = size = mtime = ctime = None
		is_dir = False
		for line in stdout:
			line = line.rstrip('\r\n')
			if not line:
				break
			if line.startswith('Path = '):
				path = line[len('Path = '):].replace(os.sep, '/')
			elif line.startswith('Folder = '):
				folder = line[len('Folder = '):]
				is_dir = is_dir or folder == '+'
			elif line.startswith('Size = '):
				size_str = line[len('Size = '):]
				if size_str:
					size = int(size_str)
			elif line.startswith('Modified = '):
				mtime = _parse_7zip_time(line[len('Modified = '):])
			elif line.startswith('Created = '):
				ctime = _parse_7zip_time(line[len('Created = '):])
			elif line.startswith('Attributes = '):
				attributes = line[len('Attributes = '):]
				is_dir = is_dir or attributes.startswith('D')
		if path:
			return _FileInfo(path, is_dir, size, mtime, ctime)
	def _put_in_cache(self, zip_path, file_info):
		for field in file_info._fields:
			if field != 'path':
				self.cache.put(
					zip_path + '/' + file_info.path, field,
					getattr(file_info, field)
				)

class _7zipTaskWithProgress(Task):
	def run_7zip_with_progress(self, args, **kwargs):
		pty = kwargs.pop('pty', True)
		with _7zip(args, pty=pty, **kwargs) as process:
			for line in process.stdout_lines:
				try:
					self.check_canceled()
				except Task.Canceled:
					process.kill()
					raise
				# The \r appears on Windows only:
				match = re.match('\r? *(\\d{1,3})% ', line)
				if match:
					percent = int(match.group(1))
					# At least on Linux, 7za shows progress going from 0 to
					# 100% twice. The second pass is much faster - maybe
					# some kind of verification? Only show the first round:
					if percent > self.get_progress():
						self.set_progress(percent)

class AddToArchive(_7zipTaskWithProgress):
	def __init__(self, zip_fs, fman_fs, src_ospath, zip_path, path_in_zip):
		if not path_in_zip:
			raise ValueError(
				'Must specify the destination path inside the archive'
			)
		super().__init__('Packing ' + os.path.basename(src_ospath), size=100)
		self._zip_fs = zip_fs
		self._fman_fs = fman_fs
		self._src_ospath = src_ospath
		self._zip_path = zip_path
		self._path_in_zip = path_in_zip
	def __call__(self):
		with TemporaryDirectory() as tmp_dir:
			dest = Path(tmp_dir, *self._path_in_zip.split('/'))
			dest.parent.mkdir(parents=True, exist_ok=True)
			src = Path(self._src_ospath)
			if PLATFORM == 'Windows':
				src = Path(_native_path(self._src_ospath))
			try:
				dest.symlink_to(src, src.is_dir())
			except OSError:
				# This for instance happens on non-NTFS drives on Windows.
				# We need to incur the cost of physically copying the file:
				self._fman_fs.copy(as_url(src), as_url(dest))
			args = ['a', self._zip_path, self._path_in_zip]
			password = archive_password.get_password(self._zip_path)
			if password is not None:
				args.append('-p')
				if self._zip_path.lower().endswith('.zip'):
					args.append('-mem=AES256')
				# shortcut: Unix's pty-based progress runner can echo supplied stdin.
				self.run_7zip_with_progress(
					args, cwd=tmp_dir, stdin_text=password + '\n',
					pty=PLATFORM == 'Windows'
				)
			else:
				self.run_7zip_with_progress(args, cwd=tmp_dir)
			dest_path = self._zip_path + '/' + self._path_in_zip
			self._zip_fs.notify_file_added(dest_path)

class Extract(_7zipTaskWithProgress):
	def __init__(self, fman_fs, zip_path, path_in_zip, dst_ospath):
		super().__init__(
			'Extracting ' + _basename(zip_path, path_in_zip), size=100
		)
		self._fman_fs = fman_fs
		self._zip_path = zip_path
		self._path_in_zip = path_in_zip
		self._dst_ospath = dst_ospath
	def __call__(self):
		password = archive_password.get_password(self._zip_path)
		while True:
			# A failed 7-Zip extraction may leave empty files behind, so each
			# password attempt must write to a fresh temporary directory.
			tmp_dir = _create_temp_dir_next_to(self._dst_ospath)
			try:
				args = ['x', self._zip_path, '-o' + tmp_dir.name]
				if self._path_in_zip:
					args.insert(2, self._path_in_zip)
				try:
					if password is None:
						self.run_7zip_with_progress(args)
					else:
						self.run_7zip_with_progress(
							args, stdin_text=password + '\n',
							pty=PLATFORM == 'Windows'
						)
				except _7zipError as error:
					if not archive_password.is_password_error(error.output or ''):
						raise
					archive_password.forget_password(self._zip_path)
					password = archive_password.ask_password(
						self._zip_path,
						self,
						wrong_password=password is not None,
					)
					continue
				if password is not None:
					archive_password.remember_password(self._zip_path, password)
				# Use fman.fs.move(...) so fman's file:// caches are notified of the
				# new file:
				self._fman_fs.move(
					join(as_url(tmp_dir.name), self._path_in_zip),
					as_url(self._dst_ospath)
				)
				return
			finally:
				try:
					tmp_dir.cleanup()
				except FileNotFoundError:
					# Moving the archive root may move the temp directory itself.
					pass

class ExtractBatch(_7zipTaskWithProgress):
	def __init__(self, fman_fs, zip_path, paths, remove_sources=None):
		sources = [src_url for _path, _dst, src_url in paths]
		super().__init__(
			'Extracting ' + _basename(zip_path, paths[0][0]), size=100
		)
		self.transfer_sources = sources
		self._fman_fs = fman_fs
		self._zip_path = zip_path
		self._paths = paths
		self._remove_sources = remove_sources
	def __call__(self):
		password = archive_password.get_password(self._zip_path)
		while True:
			# A failed attempt may leave partial files, so retry into a fresh dir.
			tmp_dir = _create_temp_dir_next_to(self._paths[0][1])
			try:
				list_file = Path(tmp_dir.name, 'paths.txt')
				list_file.write_text(
					'\n'.join(path for path, _dst, _src in self._paths) + '\n',
					encoding='utf-8'
				)
				args = [
					'x', self._zip_path, '@' + str(list_file),
					'-o' + tmp_dir.name, '-scsUTF-8', '-spd'
				]
				try:
					if password is None:
						self.run_7zip_with_progress(args)
					else:
						self.run_7zip_with_progress(
							args, stdin_text=password + '\n',
							pty=PLATFORM == 'Windows'
						)
				except _7zipError as error:
					if not archive_password.is_password_error(error.output or ''):
						raise
					archive_password.forget_password(self._zip_path)
					password = archive_password.ask_password(
						self._zip_path, self, wrong_password=password is not None
					)
					continue
				if password is not None:
					archive_password.remember_password(self._zip_path, password)
				with zip_batch.extracted_moves(
					self._fman_fs, self._remove_sources
				) as move:
					for path_in_zip, dst_ospath, _src_url in self._paths:
						self.check_canceled()
						src = os.path.join(tmp_dir.name, *path_in_zip.split('/'))
						move(src, dst_ospath, path_in_zip)
				return
			finally:
				try:
					tmp_dir.cleanup()
				except FileNotFoundError:
					pass

class CopyBetweenArchives(Task):
	def __init__(
		self, zip_fs, fman_fs, src_zip_path, path_in_src_zip, dst_zip_path,
		path_in_dst_zip
	):
		title = 'Copying ' + _basename(src_zip_path, path_in_src_zip)
		super().__init__(title, size=200)
		self._zip_fs = zip_fs
		self._fman_fs = fman_fs
		self._src_zip_path = src_zip_path
		self._path_in_src_zip = path_in_src_zip
		self._dst_zip_path = dst_zip_path
		self._path_in_dst_zip = path_in_dst_zip
	def __call__(self):
		with TemporaryDirectory() as tmp_dir:
			src_basename = self._path_in_src_zip.rsplit('/', 1)[-1]
			# Give temp dir the same name as the source file; This leads to the
			# correct name being displayed in the progress dialog:
			tmp_dst_ospath = os.path.join(tmp_dir, src_basename)
			self.run(Extract(
				self._fman_fs, self._src_zip_path, self._path_in_src_zip,
				tmp_dst_ospath
			))
			self.run(AddToArchive(
				self._zip_fs, self._fman_fs, tmp_dst_ospath, self._dst_zip_path,
				self._path_in_dst_zip
			))

class Rename(_7zipTaskWithProgress):
	def __init__(self, zip_fs, zip_path, src_in_zip, dst_in_zip):
		super().__init__('Renaming ' + src_in_zip.rsplit('/', 1)[-1], size=100)
		self._fs = zip_fs
		self._zip_path = zip_path
		self._src_in_zip = src_in_zip
		self._dst_in_zip = dst_in_zip
	def __call__(self, *args, **kwargs):
		with self._fs._preserve_empty_parent(self._zip_path, self._src_in_zip):
			self.run_7zip_with_progress(
				['rn', self._zip_path, self._src_in_zip, self._dst_in_zip]
			)
		self._fs.notify_file_removed(self._zip_path + '/' + self._src_in_zip)
		self._fs.notify_file_added(self._zip_path + '/' + self._dst_in_zip)

def _basename(zip_path, path_in_zip):
	sep = ('/' if path_in_zip else '')
	return (zip_path + sep + path_in_zip).rsplit('/', 1)[-1]

def _run_7zip(args, cwd=None, pty=False, stdin_text=None):
	with _7zip(args, cwd=cwd, pty=pty, stdin_text=stdin_text) as process:
		for _ in process.stdout_lines:
			pass

def _create_temp_dir_next_to(path):
	parent = str(Path(path).parent)
	if PLATFORM == 'Windows':
		parent = _native_path(parent)
	return TemporaryDirectory(
		dir=parent, prefix='', suffix='.tmp'
	)

def _native_path(path):
	return as_os_path(as_url(path))

class _7zip:

	_7ZIP_WARNING = 1

	def __init__(self, args, cwd=None, pty=False, kill=False, stdin_text=None):
		self._args = args
		self._cwd = cwd
		self._pty = pty
		self._kill = kill
		self._stdin_text = stdin_text
		self._killed = False
		self._process = None
		self._stdout_lines = deque(maxlen=100)
	def __enter__(self):
		if PLATFORM == 'Windows':
			cls = Popen7ZipWindowsWithProgress if self._pty else Popen7ZipWindows
		else:
			cls = Run7ZipViaPty if self._pty else Popen7ZipUnix
		self._process = cls(self._args, self._cwd, stdin_text=self._stdin_text)
		return self
	@property
	def stdout_lines(self):
		for line in self._process.stdout:
			self._stdout_lines.append(line)
			yield line
	def kill(self):
		self._killed = True
		self._process.kill()
	def wait(self):
		return self._process.wait()
	def __exit__(self, exc_type, exc_val, exc_tb):
		try:
			if self._kill:
				self._process.kill()
				self._process.wait()
			else:
				exit_code = self._process.wait()
				if self._killed:
					remove_7zip_temp_archive(self._args, self._cwd)
				elif exit_code and exit_code != self._7ZIP_WARNING:
					raise _7zipError(
						exit_code, self._args, ''.join(self._stdout_lines)
					)
		finally:
			self._process.stdout.close()

# 7-Zip commands that rewrite an existing archive in place:
_7ZIP_UPDATE_COMMANDS = ('a', 'd', 'rn', 'u')

def remove_7zip_temp_archive(args, cwd=None):
	"""
	While updating an archive, 7-Zip writes a sibling '<archive>.tmp' and
	renames it when done. Interrupting it with Ctrl+C used to let it clean
	that up itself, but we cancel by killing the process - so remove the
	leftover here.
	"""
	operands = [arg for arg in args if not arg.startswith('-')]
	if len(operands) < 2 or operands[0] not in _7ZIP_UPDATE_COMMANDS:
		return
	temp_archive_path = os.path.join(cwd or '.', operands[1] + '.tmp')
	if PLATFORM == 'Windows':
		temp_archive_path = _native_path(temp_archive_path)
	temp_archive = Path(temp_archive_path)
	try:
		temp_archive.unlink()
	except OSError:
		# Never existed, or 7-Zip removed it / still holds it open. Leaving a
		# stray .tmp behind must not break canceling.
		pass

class _7zipError(CalledProcessError):
	def __str__(self):
		result = '7-Zip with args %r returned non-zero exit status %d' % \
				 (self.cmd, self.returncode)
		if self.output:
			result += '. Output: %r' % re.sub('(\r?\n)+', ' ', self.output)
		return result

class Popen7Zip:
	def __init__(self, args, cwd, env, encoding=None, stdin_text=None, **kwargs):
		# We need to supply stdin and stderr != None because otherwise on
		# Windows, when fman is run as a GUI app, we get:
		# 	OSError: [WinError 6] The handle is invalid
		# This is likely caused by https://bugs.python.org/issue3905.
		self._process = Popen(
			[SEVEN_ZIP_BINARY] + args, stdout=PIPE,
			stderr=STDOUT if stdin_text is not None else DEVNULL,
			stdin=PIPE if stdin_text is not None else DEVNULL,
			cwd=cwd, env=env, **kwargs
		)
		if stdin_text is not None:
			self._process.stdin.write(stdin_text.encode('utf-8'))
			self._process.stdin.close()
		self.stdout = SourceClosingTextIOWrapper(self._process.stdout, encoding)
	def kill(self):
		self._process.kill()
	def wait(self):
		return self._process.wait()

class Popen7ZipWindows(Popen7Zip):
	def __init__(self, args, cwd, stdin_text=None):
		args = _get_7zip_args_windows(args)
		super().__init__(
			args, cwd, env=None, encoding='utf-8', stdin_text=stdin_text,
			startupinfo=self._get_startupinfo()
		)
	def _get_startupinfo(self):
		from subprocess import STARTF_USESHOWWINDOW, SW_HIDE, STARTUPINFO
		result = STARTUPINFO()
		result.dwFlags = STARTF_USESHOWWINDOW
		result.wShowWindow = SW_HIDE
		return result

def _get_7zip_args_windows(args):
	# UTF-8 preserves archive names that are not representable in the Windows
	# system code page.
	return ['-sccUTF-8'] + [_with_extended_path(arg) for arg in args]

def _with_extended_path(argument):
	option = ''
	path = argument
	if argument.startswith('-o'):
		option, path = '-o', argument[2:]
	elif argument.startswith('@'):
		option, path = '@', argument[1:]
	if os.path.isabs(path) and not path.startswith('\\\\?\\'):
		path = _native_path(path)
	return option + path

class Popen7ZipUnix(Popen7Zip):
	def __init__(self, args, cwd, stdin_text=None):
		env, encoding = _get_7zip_env_encoding_unix()
		super().__init__(args, cwd, env, encoding=encoding, stdin_text=stdin_text)

def _get_7zip_env_encoding_unix():
	# According to the README in its source code distribution, p7zip can
	# only handle unicode file names properly if the environment is UTF-8:
	env = {'LANG': 'en_US.UTF-8'}
	# Force encoding because TextIOWrapper uses ASCII if
	# locale.getpreferredencoding(False) happens to be None:
	encoding = 'utf-8'
	return env, encoding

class Run7ZipViaPty:
	"""
	When run from a terminal, 7-Zip displays progress information for some
	operations. This works as follows: It prints a line, say
		 41% + Picture.jpg
	Then, it outputs ASCII control characters that *delete* the line again. In
	the above example on Linux, this would be 18 * '\b', the Backspace
	character. Next, it "overwrites" the existing characters with 18 * ' '.
	Finally, it outputs the new line:
		 59% + Picture.jpg

	Unlike Popen, this class lets us read the progress information as it is
	written by 7-Zip. This is achieved by 1) faking a pseudo-terminal (hence the
	name "Pty") and 2) by faithfully interpreting '\b' in the subprocess's
	output.
	"""

	class Stdout:
		def __init__(self, fd, encoding):
			self._fd = fd
			self._encoding = encoding
			self._source = BufferedReader(FileIO(self._fd))
		def __iter__(self):
			buffer = b''
			prev_len_delta = 0
			curr_line = lambda: buffer.decode(self._encoding)
			while True:
				try:
					b = self._source.read(1)
				except OSError:
					yield curr_line()
					break
				if b == b'':
					yield curr_line()
					break
				elif b == b'\b':
					if prev_len_delta == 1:
						line = curr_line()
						if line.strip():
							yield line
					buffer = buffer[:-1]
					prev_len_delta = -1
				else:
					buffer += b
					if b == b'\n':
						yield curr_line()
						buffer = b''
						prev_len_delta = 0
					else:
						prev_len_delta = 1
		def close(self):
			self._source.close()

	def __init__(self, args, cwd, stdin_text=None):
		env, encoding = _get_7zip_env_encoding_unix()
		self._pid, fd = self._spawn(
			[SEVEN_ZIP_BINARY] + args, cwd, env,
			stdin_is_terminal=stdin_text is not None
		)
		if stdin_text is not None:
			os.write(fd, stdin_text.encode('utf-8'))
		self.stdout = self.Stdout(fd, encoding=encoding)
	def kill(self):
		os.kill(self._pid, signal.SIGTERM)
	def wait(self):
		return os.waitpid(self._pid, 0)[1]
	def _spawn(self, argv, cwd=None, env=None, stdin_is_terminal=True):
		# Copied and adapted from pty.spawn(...).
		import pty # <- import late because pty is not available on Windows.
		pid, master_fd = pty.fork()
		if pid == pty.CHILD:
			# In some magical way, this code is executed in the forked child
			# process.
			if not stdin_is_terminal:
				# An encrypted archive makes 7-Zip ask for its password on
				# the terminal, which nobody answers: the task would hang
				# without output, so it could not even be canceled. At EOF,
				# 7-Zip exits with "Enter password:", a password error.
				devnull = os.open(os.devnull, os.O_RDONLY)
				os.dup2(devnull, 0)
				os.close(devnull)
			if cwd is not None:
				os.chdir(cwd)
			if env is not None:
				os.environ = env
			os.execlp(argv[0], *argv)
		# Else a pane terminal's shell started meanwhile holds it open.
		os.set_inheritable(master_fd, False)
		return pid, master_fd

class Popen7ZipWindowsWithProgress(Popen7ZipWindows):
	r"""
	7-Zip only prints progress when it thinks it is attached to a terminal -
	unless -bsp1 is given, which redirects the progress stream to stdout. That
	makes a pseudo-terminal unnecessary on Windows: winpty's ConPTY backend was
	roughly 6x slower than a plain pipe and needed extra files (conpty.dll,
	OpenConsole.exe) bundled next to the frozen app.

	Progress lines look like ' 12% 142 - some\file.txt' and are terminated by a
	lone '\r', which the TextIOWrapper around stdout turns into a line break.
	"""
	def __init__(self, args, cwd, stdin_text=None):
		super().__init__(['-bsp1'] + args, cwd, stdin_text=stdin_text)

class ZipFileSystem(_7ZipFileSystem):
	scheme = 'zip://'

class SevenZipFileSystem(_7ZipFileSystem):
	scheme = '7z://'

class TarFileSystem(_7ZipFileSystem):
	scheme = 'tar://'

def _parse_7zip_time(value):
	if not value:
		return None
	# 7-Zip 26 adds fractional seconds, which older parsing rejected.
	return datetime.strptime(value[:19], '%Y-%m-%d %H:%M:%S')

_FileInfo = namedtuple(
	'_FileInfo', ('path', 'is_dir', 'size_bytes', 'mtime', 'ctime')
)

class SourceClosingTextIOWrapper(TextIOWrapper):
	def close(self):
		super().close()
		self.buffer.close()
