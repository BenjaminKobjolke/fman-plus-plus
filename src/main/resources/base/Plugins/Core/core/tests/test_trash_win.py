import os
import tempfile
from contextlib import ExitStack
from importlib.util import find_spec
from unittest import TestCase
from unittest.mock import patch

from fman import PLATFORM, Task


class TrashWindowsTest(TestCase):
	def setUp(self):
		if PLATFORM != 'Windows':
			self.skipTest('Windows only')
		try:
			if find_spec('pythoncom') is None:
				self.skipTest('pywin32 is not installed')
			from win32com.shell import shell, shellcon
		except ImportError:
			self.skipTest('pywin32 is not installed')
		from core import trash_win
		self.trash_win = trash_win
		self.shell = shell
		self.shellcon = shellcon

	def test_canceled_sink_aborts_before_recycle(self):
		task = _Task(canceled=True)
		sink = self.trash_win.ProgressSink(task)
		with self.assertRaises(self.trash_win.COMException) as error:
			sink.PreDeleteItem(
				self.shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE, None
			)
		self.assertEqual(self.trash_win.E_ABORT, error.exception.hresult)

	def test_sink_shows_waiting_text_and_preserves_recycle_check(self):
		task = _Task()
		sink = self.trash_win.ProgressSink(task)
		result = sink.PreDeleteItem(
			self.shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE, None
		)
		self.assertEqual(0, result)
		self.assertEqual(
			self.trash_win.WAITING_TEXT, task.cancel_text
		)

	def test_sink_reports_completed_items_as_task_progress(self):
		task = _Task(size=2)
		sink = self.trash_win.ProgressSink(task)
		sink.PostDeleteItem(0, None, 0, 0)
		self.assertEqual([1], task.progress)

	def test_delete_batches_paths_in_one_shell_operation(self):
		fileop = _FileOperation()
		with self._patch_file_operation(fileop):
			self.trash_win.delete(
				['C:\\first.txt', 'C:\\second.txt'], _Task(size=2), to_trash=True
			)
		self.assertEqual(['C:\\first.txt', 'C:\\second.txt'],
			fileop.deleted_items)
		self.assertEqual(1, fileop.perform_count)
		self.assertEqual(0x20080000, fileop.flags & 0x20080000)

	def test_permanent_batch_does_not_set_recycle_bin_flags(self):
		fileop = _FileOperation()
		with self._patch_file_operation(fileop):
			self.trash_win.delete(['C:\\first.txt'], _Task(size=1),
				to_trash=False)
		self.assertFalse(fileop.flags & self.shellcon.FOF_ALLOWUNDO)

	def _patch_file_operation(self, fileop):
		patches = ExitStack()
		patches.enter_context(patch.object(self.trash_win.pythoncom, 'CoInitialize'))
		patches.enter_context(patch.object(self.trash_win.pythoncom, 'CoUninitialize'))
		patches.enter_context(patch.object(
			self.trash_win.pythoncom, 'CoCreateInstance', return_value=fileop
		))
		patches.enter_context(patch.object(
			self.trash_win.pythoncom, 'WrapObject', side_effect=lambda obj, _: obj
		))
		patches.enter_context(patch.object(
			self.shell, 'SHCreateItemFromParsingName',
			side_effect=lambda path, *_: path,
		))
		return patches

	def test_canceled_shell_operation_leaves_folder_in_place(self):
		with tempfile.TemporaryDirectory() as folder:
			with open(os.path.join(folder, 'file.txt'), 'w') as file:
				file.write('content')
			with self.assertRaises(Task.Canceled):
				self.trash_win.send_to_trash(folder, _Task(canceled=True))
			self.assertTrue(os.path.isdir(folder))


class _Task:
	Canceled = Task.Canceled

	def __init__(self, canceled=False, size=1):
		self.canceled = canceled
		self.cancel_text = None
		self.size = size
		self.progress = []
	def check_canceled(self):
		if self.canceled:
			raise self.Canceled()
	def set_cancel_text(self, text):
		self.cancel_text = text
	def get_size(self):
		return self.size
	def set_progress(self, progress):
		self.progress.append(progress)


class _FileOperation:
	def __init__(self):
		self.deleted_items = []
		self.perform_count = 0
		self.flags = 0
	def SetOperationFlags(self, flags):
		self.flags = flags
	def DeleteItem(self, item, sink):
		self.deleted_items.append(item)
	def Advise(self, sink):
		pass
	def PerformOperations(self):
		self.perform_count += 1
		return 0
	def GetAnyOperationsAborted(self):
		return False
