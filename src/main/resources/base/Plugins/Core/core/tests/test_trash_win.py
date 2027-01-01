import os
import shutil
import tempfile
from contextlib import ExitStack
from importlib.util import find_spec
from unittest import TestCase
from unittest.mock import patch

from fman import PLATFORM, Task
from fman.url import as_os_path, as_url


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
	def test_delete_splits_paths_into_chunks(self):
		paths = ['C:\\file%d.txt' % index for index in range(450)]
		fileops = []
		with self._patch_file_operation(fileops):
			self.trash_win.delete(paths, _Task(size=450), to_trash=True)
		self.assertEqual([200, 200, 50],
			[len(fileop.deleted_items) for fileop in fileops])
		self.assertEqual(paths,
			[item for fileop in fileops for item in fileop.deleted_items])
		self.assertEqual([1, 1, 1], [fileop.perform_count for fileop in fileops])
	def test_cancel_stops_before_the_next_chunk(self):
		task = _Task(size=450)
		fileops = []
		def cancel():
			task.canceled = True
		with self._patch_file_operation(fileops, on_perform=cancel):
			with self.assertRaises(Task.Canceled):
				self.trash_win.delete(
					['C:\\file%d.txt' % index for index in range(450)], task,
					to_trash=True,
				)
		self.assertEqual(1, len(fileops))
	def test_long_path_is_resolved_one_shell_item_at_a_time(self):
		path = 'C:\\' + '\\'.join(['deep'] * 60) + '\\file.txt'
		root = object()
		child = object()
		components = []
		with patch.object(
			self.shell, 'SHCreateItemFromParsingName', return_value=root
		), patch.object(
			self.shell, 'SHCreateItemFromRelativeName',
			side_effect=lambda parent, name, *_: components.append((parent, name))
				or child
		):
			item = self.trash_win._create_shell_item(path)
		self.assertIs(child, item)
		self.assertEqual(root, components[0][0])
		self.assertEqual(['deep'] * 60 + ['file.txt'], [name for _, name in components])

	def test_permanent_batch_does_not_set_recycle_bin_flags(self):
		fileop = _FileOperation()
		with self._patch_file_operation(fileop):
			self.trash_win.delete(['C:\\first.txt'], _Task(size=1),
				to_trash=False)
		self.assertFalse(fileop.flags & self.shellcon.FOF_ALLOWUNDO)

	def _patch_file_operation(self, fileop, on_perform=None):
		"""fileop: one fake for every operation, or a list that collects a new
		fake per created operation."""
		def create(*_):
			if not isinstance(fileop, list):
				return fileop
			fileop.append(_FileOperation(on_perform))
			return fileop[-1]
		patches = ExitStack()
		patches.enter_context(patch.object(self.trash_win.pythoncom, 'CoInitialize'))
		patches.enter_context(patch.object(self.trash_win.pythoncom, 'CoUninitialize'))
		patches.enter_context(patch.object(
			self.trash_win.pythoncom, 'CoCreateInstance', side_effect=create
		))
		patches.enter_context(patch.object(
			self.trash_win.pythoncom, 'WrapObject', side_effect=lambda obj, _: obj
		))
		patches.enter_context(patch.object(
			self.shell, 'SHCreateItemFromParsingName',
			side_effect=lambda path, *_: path,
		))
		patches.enter_context(patch.object(
			self.trash_win, '_create_shell_item', side_effect=lambda path: path
		))
		return patches

	def test_canceled_shell_operation_leaves_folder_in_place(self):
		with tempfile.TemporaryDirectory() as folder:
			with open(os.path.join(folder, 'file.txt'), 'w') as file:
				file.write('content')
			with self.assertRaises(Task.Canceled):
				self.trash_win.send_to_trash(folder, _Task(canceled=True))
			self.assertTrue(os.path.isdir(folder))
	def test_long_path_is_recycled(self):
		with tempfile.TemporaryDirectory() as folder:
			path = folder
			for index in range(6):
				path = os.path.join(path, 'deep-directory-' + str(index) * 30)
				os.mkdir(as_os_path(as_url(path)))
			path = os.path.join(path, 'long-path.txt')
			with open(as_os_path(as_url(path)), 'w') as file:
				file.write('recycled')
			self.assertGreater(len(path), 260)

			self.trash_win.send_to_trash(as_os_path(as_url(path)), _Task())

			self.assertFalse(os.path.exists(as_os_path(as_url(path))))

	def test_trailing_space_or_dot_recycles_the_item_not_its_sibling(self):
		for name in ('foo  ', 'foo.'):
			with self.subTest(name=name):
				folder = self._folder_with(name, 'foo')
				self.trash_win.send_to_trash(
					as_os_path(as_url(os.path.join(folder, name))), _Task()
				)
				self.assertEqual(['foo'], os.listdir(folder))

	def test_item_below_trailing_space_folder_is_recycled(self):
		folder = self._folder_with('foo  ', 'foo')
		self.trash_win.send_to_trash(
			os.path.join(folder, 'foo  ', 'file.txt'), _Task()
		)
		self.assertEqual(['foo', 'foo  '], sorted(os.listdir(folder)))
		self.assertEqual([], os.listdir(os.path.join(folder, 'foo  ')))
		self.assertEqual(['file.txt'], os.listdir(os.path.join(folder, 'foo')))

	def test_failed_or_canceled_recycle_restores_the_trailing_space_name(self):
		for error, expected in (
			(FileNotFoundError(2, 'not found'), OSError),
			(Task.Canceled(), Task.Canceled),
			(None, OSError),
		):
			with self.subTest(error=error):
				folder = self._folder_with('foo  ')
				with patch.object(self.trash_win, 'delete', side_effect=error), \
						self.assertRaises(expected) as raised:
					self.trash_win.send_to_trash(
						os.path.join(folder, 'foo  '), _Task()
					)
				# The delete task ignores FileNotFoundError, hiding the failure.
				self.assertNotIsInstance(raised.exception, FileNotFoundError)
				self.assertEqual(['foo  '], os.listdir(folder))

	def _folder_with(self, *names):
		folder = as_os_path(as_url(tempfile.mkdtemp()))
		self.addCleanup(shutil.rmtree, folder)
		for name in names:
			os.mkdir(os.path.join(folder, name))
			with open(os.path.join(folder, name, 'file.txt'), 'w'):
				pass
		return folder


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
	def __init__(self, on_perform=None):
		self.deleted_items = []
		self.perform_count = 0
		self.flags = 0
		self._on_perform = on_perform
	def SetOperationFlags(self, flags):
		self.flags = flags
	def DeleteItem(self, item, sink):
		self.deleted_items.append(item)
	def Advise(self, sink):
		pass
	def PerformOperations(self):
		self.perform_count += 1
		if self._on_perform is not None:
			self._on_perform()
		return 0
	def GetAnyOperationsAborted(self):
		return False
