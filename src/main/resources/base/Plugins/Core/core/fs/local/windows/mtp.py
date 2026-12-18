"""Browse portable MTP devices through the Windows Shell namespace."""

from urllib.parse import quote, unquote

from core.util import filenotfounderror
from fman.fs import FileSystem


def _normalize_com_errors(method):
	def wrapped(self, path='', *args, **kwargs):
		try:
			return method(self, path, *args, **kwargs)
		except Exception as error:
			try:
				import pywintypes
			except ImportError:
				# A bare raise here would raise the ImportError, not error.
				raise error from None
			if isinstance(error, pywintypes.com_error):
				raise _filesystem_error(error, path)
			raise
	return wrapped


def _filesystem_error(error, path):
	hresult = getattr(error, 'hresult', error.args[0] if error.args else None)
	if hresult is not None:
		hresult &= 0xFFFFFFFF
	if hresult in (0x80070002, 0x80070003, 0x8007048F):
		return FileNotFoundError(path)
	if hresult in (0x80070005, 0x80030005):
		return PermissionError(path)
	return error


class MtpFileSystem(FileSystem):

	scheme = 'mtp://'

	def __init__(self, shell=None):
		super().__init__()
		self._shell = shell or _ShellNamespace()

	def get_devices(self):
		return self._shell.devices()

	def resolve(self, path):
		try:
			resolved = self._shell.resolve(unquote(path))
		except (OSError, ValueError):
			raise filenotfounderror(path)
		return self.scheme + quote(resolved, safe='/')

	def iterdir(self, path):
		try:
			return self._shell.iterdir(unquote(path))
		except FileNotFoundError:
			raise filenotfounderror(path)

	def exists(self, path):
		try:
			return self._shell.exists(unquote(path))
		except OSError:
			return False

	def is_dir(self, existing_path):
		try:
			return self._shell.is_dir(unquote(existing_path))
		except FileNotFoundError:
			raise filenotfounderror(existing_path)

	@_normalize_com_errors
	def open(self, path, mode):
		if mode != 'rb':
			raise ValueError("Mode must be 'rb'.")
		try:
			return self._shell.open(unquote(path), mode)
		except FileNotFoundError:
			raise filenotfounderror(path)


class _ShellNamespace:

	def devices(self):
		return [
			item[0] for item in self._children('')
			if item[2] and not item[3] and 'usb#vid_' in item[4].lower()
		]

	def resolve(self, path):
		parts = _parts(path)
		if not parts or not self.exists(path):
			raise FileNotFoundError(path)
		return '/'.join(parts)

	def iterdir(self, path):
		folder = self._folder(path)
		return [item[0] for item in self._children(path, folder)]

	def exists(self, path):
		if not path:
			return True
		try:
			self._item(path)
		except FileNotFoundError:
			return False
		return True

	def is_dir(self, path):
		if not path:
			return True
		_, _, is_folder, _ = self._item(path)
		return is_folder

	def open(self, path, mode):
		if mode != 'rb':
			raise ValueError("Mode must be 'rb'.")
		folder, pidl, is_folder, _ = self._item(path)
		if is_folder:
			raise IsADirectoryError(path)
		import pythoncom
		stream = folder.BindToStorage(pidl, None, pythoncom.IID_IStream)
		return _ComStreamReader(stream)

	@_normalize_com_errors
	def _children(self, path, folder=None):
		import pythoncom
		from win32com.shell import shell, shellcon
		if folder is None:
			folder = shell.SHGetFolderLocation(
				0, shellcon.CSIDL_DRIVES, 0, 0
			)
			folder = shell.SHGetDesktopFolder().BindToObject(
				folder, None, shell.IID_IShellFolder
			)
		flags = shellcon.SHCONTF_FOLDERS | shellcon.SHCONTF_NONFOLDERS
		result = []
		for pidl in folder.EnumObjects(0, flags):
			try:
				name = folder.GetDisplayNameOf(pidl, shellcon.SHGDN_NORMAL)
				parsing_name = folder.GetDisplayNameOf(
					pidl, shellcon.SHGDN_FORPARSING
				)
				attributes = folder.GetAttributesOf(
					[pidl], shellcon.SFGAO_FOLDER | shellcon.SFGAO_FILESYSTEM
				)
				is_folder = bool(attributes & shellcon.SFGAO_FOLDER)
				is_filesystem = bool(attributes & shellcon.SFGAO_FILESYSTEM)
				result.append((
					name, pidl, is_folder, is_filesystem, parsing_name, folder
				))
			except FileNotFoundError:
				continue
		return result

	@_normalize_com_errors
	def _folder(self, path):
		from win32com.shell import shell
		folder = self._root()
		for name in _parts(path):
			item = self._find_child(folder, name)
			if not item[2]:
				raise FileNotFoundError(path)
			folder = folder.BindToObject(
				item[1], None, shell.IID_IShellFolder
			)
		return folder

	@_normalize_com_errors
	def _item(self, path):
		parts = _parts(path)
		if not parts:
			raise FileNotFoundError(path)
		folder = self._root()
		item = None
		for name in parts:
			item = self._find_child(folder, name)
			if name != parts[-1]:
				if not item[2]:
					raise FileNotFoundError(path)
				from win32com.shell import shell
				folder = folder.BindToObject(
					item[1], None, shell.IID_IShellFolder
				)
		return folder, item[1], item[2], item[3]

	def _find_child(self, folder, name):
		for item in self._children('', folder):
			if item[0] == name:
				return item
		raise FileNotFoundError(name)

	@_normalize_com_errors
	def _root(self, path=''):
		from win32com.shell import shell, shellcon
		pidl = shell.SHGetFolderLocation(0, shellcon.CSIDL_DRIVES, 0, 0)
		return shell.SHGetDesktopFolder().BindToObject(
			pidl, None, shell.IID_IShellFolder
		)


class _ComStreamReader:

	def __init__(self, stream):
		self._stream = stream

	def read(self, size=-1):
		if size < 0:
			chunks = []
			while True:
				chunk = self._stream.Read(65536)
				if not chunk:
					return b''.join(chunks)
				chunks.append(chunk)
		return self._stream.Read(size)

	def __enter__(self):
		return self

	def __exit__(self, exc_type, exc_value, traceback):
		self.close()

	def close(self):
		self._stream = None


def _parts(path):
	return [part for part in path.replace('\\', '/').split('/') if part]
