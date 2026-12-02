"""Windows Recycle Bin support with cancellation during the shell scan."""

from os import path as op
from platform import version

from fman import Task
from send2trash.compat import text_type
from send2trash.win.IFileOperationProgressSink import \
	FileOperationProgressSink as _FileOperationProgressSink
import pythoncom
import pywintypes
import winerror
from win32com.server.exception import COMException
from win32com.shell import shell, shellcon


WAITING_TEXT = 'Canceling... waiting for Windows to finish deleting the items.'
E_ABORT = winerror.E_ABORT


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
	delete([path], task, to_trash=True)


def delete(paths, task, to_trash):
	paths = [_prepare_path(path) for path in paths]
	pythoncom.CoInitialize()
	try:
		fileop = pythoncom.CoCreateInstance(
			shell.CLSID_FileOperation,
			None,
			pythoncom.CLSCTX_ALL,
			shell.IID_IFileOperation,
		)
		flags = _operation_flags(shellcon, to_trash)
		fileop.SetOperationFlags(flags)
		sink = pythoncom.WrapObject(
			ProgressSink(task), shell.IID_IFileOperationProgressSink
		)
		for path in paths:
			item = _create_shell_item(path)
			fileop.DeleteItem(item, sink)
		result = fileop.PerformOperations()
		aborted = fileop.GetAnyOperationsAborted()
		if result or aborted:
			if aborted:
				try:
					task.check_canceled()
				except Task.Canceled:
					raise
			raise OSError(None, None, paths[0], result)
	except pywintypes.com_error as error:
		if error.hresult == E_ABORT:
			try:
				task.check_canceled()
			except Task.Canceled:
				raise
		raise OSError(None, error.strerror, paths[0], error.hresult)
	finally:
		task.set_cancel_text(None)
		pythoncom.CoUninitialize()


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
