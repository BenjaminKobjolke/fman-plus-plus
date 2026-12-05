from core.fs.local.windows.network import NetworkFileSystem
from core.fs.local.windows.mtp import MtpFileSystem
from core.util import filenotfounderror, format_size
from ctypes import windll
from fman.fs import FileSystem, Column
from fman.url import as_url, splitscheme
from urllib.parse import quote

import ctypes
import shutil
import string

_DRIVE_REMOTE = 4
_DRIVE_REMOVABLE = 2

class DrivesFileSystem(FileSystem):

	scheme = 'drives://'

	NETWORK = 'Network...'

	def get_default_columns(self, path):
		return tuple(
			column.__module__ + '.' + column.__name__
			for column in (DriveName, DriveSize, DriveFree)
		)
	def resolve(self, path):
		if not path:
			# Showing the list of all drives:
			return self.scheme
		if path in self._get_drives():
			return as_url(path + '\\')
		if path == self.NETWORK:
			return NetworkFileSystem.scheme
		if path in _get_mtp_devices():
			return MtpFileSystem.scheme + quote(path, safe='')
		raise filenotfounderror(path)
	def iterdir(self, path):
		if path:
			raise filenotfounderror(path)
		try:
			devices = _get_mtp_devices()
		except Exception:
			devices = []
		return self._get_drives() + devices + [self.NETWORK]
	def is_dir(self, existing_path):
		if self.exists(existing_path):
			return True
		raise filenotfounderror(existing_path)
	def exists(self, path):
		if not path or path == self.NETWORK or path in self._get_drives():
			return True
		try:
			return path in _get_mtp_devices()
		except Exception:
			return False
	def _get_drives(self):
		result = []
		bitmask = windll.kernel32.GetLogicalDrives()
		for letter in string.ascii_uppercase:
			if bitmask & 1:
				drive = letter + ':'
				if not _is_empty_removable_drive(drive):
					result.append(drive)
			bitmask >>= 1
		return result

def _get_mtp_devices():
	return MtpFileSystem().get_devices()

def _is_empty_removable_drive(path):
	volume_path = path + '\\'
	if windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(volume_path)) != _DRIVE_REMOVABLE:
		return False
	try:
		shutil.disk_usage(volume_path)
	except OSError:
		return True
	return False

def _is_remote(path):
	return windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(path)) == _DRIVE_REMOTE

class _DriveSpaceColumn(Column):
	field = None

	def _get_usage(self, url):
		scheme, path = splitscheme(url)
		if scheme != DrivesFileSystem.scheme:
			raise ValueError('Unsupported URL: %r' % url)
		if path == DrivesFileSystem.NETWORK:
			return None
		volume_path = path + '\\'
		if _is_remote(volume_path):
			return None
		try:
			return shutil.disk_usage(volume_path)
		except OSError:
			return None

	def get_str(self, url):
		usage = self._get_usage(url)
		if usage is None:
			return ''
		return format_size(getattr(usage, self.field))

	def get_sort_value(self, url, is_ascending):
		scheme, path = splitscheme(url)
		if scheme != DrivesFileSystem.scheme:
			raise ValueError('Unsupported URL: %r' % url)
		usage = self._get_usage(url)
		value = getattr(usage, self.field) if usage is not None else 0
		return path == DrivesFileSystem.NETWORK, value

class DriveSize(_DriveSpaceColumn):
	display_name = 'Size'
	field = 'total'

class DriveFree(_DriveSpaceColumn):
	display_name = 'Free'
	field = 'free'

class DriveName(Column):

	display_name = 'Name'

	def get_str(self, url):
		scheme, path = splitscheme(url)
		if scheme != 'drives://':
			raise ValueError('Unsupported URL: %r' % url)
		if path == DrivesFileSystem.NETWORK:
			return path
		result = path
		try:
			vol_name = self._get_volume_name(path + '\\')
		except WindowsError:
			pass
		else:
			if vol_name:
				result += ' ' + vol_name
		return result
	def get_sort_value(self, url, is_ascending):
		path = splitscheme(url)[1]
		# Always show "Network..." at the bottom/top:
		return path == DrivesFileSystem.NETWORK, self.get_str(url).lower()
	def _get_volume_name(self, volume_path):
		kernel32 = windll.kernel32
		if _is_remote(volume_path):
			return ''
		buffer = ctypes.create_unicode_buffer(1024)
		if not kernel32.GetVolumeInformationW(
			ctypes.c_wchar_p(volume_path), buffer, ctypes.sizeof(buffer),
			None, None, None, None, 0
		):
			raise ctypes.WinError()
		return buffer.value
