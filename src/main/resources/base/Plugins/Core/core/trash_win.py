"""Windows Recycle Bin support with cancellation during the shell scan."""

from errno import EINVAL
from os import path as op, rename
from platform import version

from core.util import is_changed_by_windows_shell
from fman import Task
from fman.url import as_os_path, as_url
from send2trash.compat import text_type
from send2trash.win.IFileOperationProgressSink import \
	FileOperationProgressSink as _FileOperationProgressSink
import pythoncom
import pywintypes
import winerror
from win32com.server.exception import COMException
from win32com.shell import shell, shellcon


WAITING_TEXT = 'Canceling... waiting for Windows to finish the current items.'
_NOT_RECYCLED = (
	'Windows could not move it to the Recycle Bin. '
	'Use Delete permanently instead'
)
E_ABORT = winerror.E_ABORT
# The shell scans every queued item before its first sink callback, so one
# operation over 5,000 files ignored Cancel for over 20 s. Small operations
# keep that scan short and let cancel be checked between them.
_CHUNK_SIZE = 200


class ProgressSink(_FileOperationProgressSink):
	def __init__(self, task):
		self._task = task
		self._completed = 0
		super().__init__()
	def PreDeleteItem(self, flags, item):
		try:
			self._task.check_canceled()
		except Task.Canceled:
			raise COMException(hresult=E_ABORT)
		self._task.set_cancel_text(WAITING_TEXT)
		return super().PreDeleteItem(flags, item)
	def PostDeleteItem(self, result, item, flags, error):
		self._completed += 1
		self._task.set_progress(min(self._completed, self._task.get_size()))
		return super().PostDeleteItem(result, item, flags, error)


def send_to_trash(path, task):
	if is_changed_by_windows_shell(path):
		_recycle_renamed(as_os_path(as_url(path)), task)
	else:
		delete([path], task, to_trash=True)


def _recycle_renamed(path, task):
	"""Recycle an item under a name that the shell can address."""
	renamed = _find_shell_path(path)
	rename(path, renamed)
	try:
		delete([renamed], task, to_trash=True)
	except FileNotFoundError:
		# Reported below: callers take this error for "already deleted".
		pass
	finally:
		if op.lexists(renamed):
			rename(renamed, path)
	if op.lexists(path):
		raise OSError(EINVAL, _NOT_RECYCLED, path)


def _find_shell_path(path):
	folder, name = op.split(path)
	while is_changed_by_windows_shell(folder):
		folder = op.dirname(folder)
	stem, extension = op.splitext(name.rstrip(' .') or 'unnamed')
	result = op.join(folder, stem + extension)
	number = 2
	while op.lexists(result):
		result = op.join(folder, '%s (%d)%s' % (stem, number, extension))
		number += 1
	return result


def delete(paths, task, to_trash):
	paths = [_prepare_path(path) for path in paths]
	pythoncom.CoInitialize()
	try:
		sink = pythoncom.WrapObject(
			ProgressSink(task), shell.IID_IFileOperationProgressSink
		)
		for start in range(0, len(paths), _CHUNK_SIZE):
			task.check_canceled()
			_perform(paths[start:start + _CHUNK_SIZE], sink, task, to_trash)
	finally:
		task.set_cancel_text(None)
		pythoncom.CoUninitialize()


def _perform(paths, sink, task, to_trash):
	try:
		# An IFileOperation performs only once, so each chunk needs its own.
		fileop = pythoncom.CoCreateInstance(
			shell.CLSID_FileOperation,
			None,
			pythoncom.CLSCTX_ALL,
			shell.IID_IFileOperation,
		)
		fileop.SetOperationFlags(_operation_flags(shellcon, to_trash))
		for path in paths:
			fileop.DeleteItem(_create_shell_item(path), sink)
		result = fileop.PerformOperations()
		aborted = fileop.GetAnyOperationsAborted()
		if result or aborted:
			if aborted:
				task.check_canceled()
			raise OSError(None, None, paths[0], result)
	except pywintypes.com_error as error:
		if error.hresult == E_ABORT:
			task.check_canceled()
		raise OSError(None, error.strerror, paths[0], error.hresult)


def _prepare_path(path):
	path = text_type(path, 'mbcs') if not isinstance(path, text_type) else path
	path = op.abspath(path) if not op.isabs(path) else path
	return path[8:] if path.startswith('\\\\?\\UNC\\') else \
		path[4:] if path.startswith('\\\\?\\') else path


def _create_shell_item(path):
	"""Build a Shell item incrementally so no Shell call sees a long path."""
	drive, remainder = op.splitdrive(path)
	root = drive + op.sep
	item = shell.SHCreateItemFromParsingName(
		root, None, shell.IID_IShellItem
	)
	components = remainder.replace(op.altsep, op.sep).strip(op.sep).split(op.sep)
	for component in components:
		if component:
			item = shell.SHCreateItemFromRelativeName(
				item, component, None, shell.IID_IShellItem
			)
	return item


def _operation_flags(shellcon, to_trash):
	flags = shellcon.FOF_NOCONFIRMATION | shellcon.FOF_NOERRORUI | \
		shellcon.FOF_SILENT | shellcon.FOFX_EARLYFAILURE
	if to_trash:
		if int(version().split('.', 1)[0]) >= 8:
			flags |= 0x20000000 | 0x00080000
		else:
			flags |= shellcon.FOF_ALLOWUNDO
	return flags
