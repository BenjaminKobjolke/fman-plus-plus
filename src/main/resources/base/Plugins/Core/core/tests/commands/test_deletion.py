from core.commands import deletion
from core.commands.deletion import (
	_Delete, _DeleteWindowsBatch, _describe, DeletePermanently,
)
from core.undo_history import TrashRecord, history
from fman import DirectoryPane, PLATFORM, Task, YES, NO, YES_TO_ALL
from fman.url import as_url
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

class DeleteTest(TestCase):
	def test_delete_task_is_minimizable(self):
		self.assertTrue(_Delete([], Mock()).minimizable)

	def test_sharing_violation_reports_that_the_file_is_in_use(self):
		delete_task = _Delete(['file:///locked.txt'], Mock())
		worker = Mock()
		task = Mock()
		task.get_title.return_value = 'Deleting locked.txt'
		error = OSError(5, 'Access is denied')
		error.winerror = 32
		with patch('core.commands.deletion.WorkerProgress'), \
				patch.object(delete_task, '_run_with_dialog', side_effect=error), \
				patch.object(delete_task, 'show_alert') as show_alert:
			delete_task._run_one(worker, task, is_last=True)
		show_alert.assert_called_once_with(
			'Error deleting locked.txt: File is in use.'
		)

	def test_parallel_delete_runs_files_before_the_final_folder(self):
		run_order = []
		file_tasks = [
			Task('Deleting file %d' % i, fn=lambda i=i: run_order.append(i), size=1)
			for i in range(4)
		]
		folder_task = Task(
			'Deleting folder', fn=lambda: run_order.append('folder'), size=1
		)
		folder_task.waits_for_earlier_tasks = True
		delete_task = _Delete(['stub://folder'], lambda _: file_tasks + [folder_task])

		with patch('core.commands.deletion.get_parallel_deletes', return_value=3), \
				patch('core.commands.deletion.get_connection_count'), \
				patch.object(delete_task, '_run_with_dialog',
					 side_effect=lambda task, progress: task()), \
				patch.object(delete_task, 'show_workers'):
			delete_task()

		self.assertCountEqual(range(4), run_order[:-1])
		self.assertEqual('folder', run_order[-1])

	def test_no_from_delete_error_stops_later_tasks(self):
		run_order = []
		failing_task = Task(
			'Deleting first',
			fn=lambda: (_ for _ in ()).throw(OSError('failed')),
			size=1,
		)
		later_task = Task(
			'Deleting later', fn=lambda: run_order.append('later'), size=1
		)
		delete_task = _Delete(
			['stub://folder'], lambda _: [failing_task, later_task]
		)

		with patch('core.commands.deletion.get_parallel_deletes', return_value=1), \
				patch.object(delete_task, '_run_with_dialog',
					 side_effect=lambda task, progress: task()), \
				patch.object(delete_task, 'show_alert', return_value=NO):
			delete_task()

		self.assertEqual([], run_order)

	def test_continue_delete_error_defaults_to_yes_in_task_dialog(self):
		delete_task = _Delete(['file:///first.txt', 'file:///second.txt'], Mock())
		worker = Mock()
		task = Mock()
		task.get_title.return_value = 'Deleting first.txt'
		error = OSError(5, 'Access is denied')
		with patch('core.commands.deletion.WorkerProgress'), \
				patch.object(delete_task, '_run_with_dialog', side_effect=error), \
				patch.object(delete_task, 'show_alert', return_value=YES) as \
						task_alert, \
				patch('core.commands.deletion.show_alert') as module_alert:
			delete_task._run_one(worker, task, is_last=False)
		task_alert.assert_called_once_with(
			'Error deleting first.txt: Access is denied. Do you want to continue?',
			YES | NO | YES_TO_ALL, YES,
		)
		module_alert.assert_not_called()

class TrashTest(TestCase):
	def setUp(self):
		history.clear()

	def tearDown(self):
		history.clear()

	def test_trash_records_only_local_files_that_are_gone(self):
		urls = ['file:///a.txt', 'ftp://host/b.txt']
		with patch('core.commands.deletion.elevation.delete', return_value=True), \
				patch('core.commands.deletion.exists', side_effect=[False]), \
				patch('core.commands.deletion.history.record') as record:
			deletion.trash(urls)
		record.assert_called_once_with(TrashRecord(('file:///a.txt',)))

	def test_trash_can_skip_recording_for_undo(self):
		with patch('core.commands.deletion.elevation.delete', return_value=True), \
				patch('core.commands.deletion.exists', return_value=False) as exists, \
				patch('core.commands.deletion.remove_comments') as remove_comments, \
				patch('core.commands.deletion.history.record') as record:
			deletion.trash(['file:///a.txt'], undoable=False)
		exists.assert_called_once_with('file:///a.txt')
		remove_comments.assert_called_once_with(('file:///a.txt',))
		record.assert_not_called()

	def test_trash_does_not_record_files_that_still_exist(self):
		with patch('core.commands.deletion.elevation.delete', return_value=True), \
				patch('core.commands.deletion.exists', return_value=True), \
				patch('core.commands.deletion.history.record') as record:
			deletion.trash(['file:///a.txt'])
		record.assert_not_called()

	def test_trash_with_unsupported_url_deletes_nothing(self):
		urls = ['file://C:/a.zip', 'zip://C:/a.zip/report.txt']
		local_task = Mock(spec=Task)
		local_task.get_size.return_value = 1
		def prepare_trash(url):
			if url.startswith('zip://'):
				raise NotImplementedError()
			return [local_task]
		with patch('core.commands.deletion.prepare_trash',
				 side_effect=prepare_trash), \
			 patch('core.commands.deletion.prepare_delete',
				 side_effect=AssertionError('Permanent delete fallback')), \
			 patch('core.commands.deletion.exists', return_value=True), \
			 patch('core.commands.deletion.submit_task') as submit_task, \
			 patch('core.commands.deletion.elevation.delete', return_value=False):
			deletion.trash(urls)
		delete_task = submit_task.call_args.args[0]
		with patch.object(delete_task, 'run') as run, \
			 patch.object(delete_task, 'show_alert') as show_alert:
			delete_task()
		run.assert_not_called()
		trash_name = 'Recycle Bin' if PLATFORM == 'Windows' else 'Trash'
		show_alert.assert_called_once_with(
			'The %s is not available in zip://. Nothing was deleted. '
			'Use Delete permanently instead.' % trash_name
		)
	def test_delete_permanently_reports_unsupported_filesystem(self):
		with patch('core.commands.deletion.show_alert', return_value=YES), \
			 patch('core.commands.deletion.elevation.delete', return_value=False), \
				 patch('core.commands.deletion.submit_task') as submit_task, \
				 patch('core.commands.deletion.prepare_delete',
					 side_effect=NotImplementedError):
			DeletePermanently(Mock(spec=DirectoryPane))(
				urls=['zip://archive.zip/file.txt']
			)
		delete_task = submit_task.call_args.args[0]
		with patch.object(delete_task, 'show_alert') as show_alert:
			delete_task()
		show_alert.assert_called_once_with(
			'Deleting files in zip:// is not supported.'
		)

	def test_confirm_delete_uses_permanent_delete_wording_and_returns_result(self):
		urls = ['file:///a.txt']
		message = (
			'Do you really want to PERMANENTLY delete a.txt? This action '
			'cannot be undone!'
		)
		with patch('core.commands.deletion.is_confirm_enabled', return_value=True), \
				patch('core.commands.deletion.show_alert', return_value=YES) as alert:
			self.assertTrue(deletion.confirm_delete(urls))
		alert.assert_called_once_with(
			message, deletion.YES | deletion.NO, deletion.YES,
			button_texts={deletion.YES: 'Delete', deletion.NO: 'Cancel'}
		)
		with patch('core.commands.deletion.is_confirm_enabled', return_value=True), \
				patch('core.commands.deletion.show_alert', return_value=deletion.NO):
			self.assertFalse(deletion.confirm_delete(urls))

	def test_confirmations_can_be_disabled_without_showing_alerts(self):
		with patch('core.commands.deletion.is_confirm_enabled', return_value=False), \
				patch('core.commands.deletion.show_alert') as show_alert:
			self.assertTrue(deletion.confirm_trash(['file:///a.txt']))
			self.assertTrue(deletion.confirm_delete(['file:///a.txt']))
		show_alert.assert_not_called()

	def test_delete_uses_elevation_then_submits_background_task_when_needed(self):
		urls = ['file:///a.txt']
		with patch('core.commands.deletion.PLATFORM', 'Windows'), \
			patch(
			'core.commands.deletion.elevation.delete', return_value=False,
		) as elevated, \
				patch('core.commands.deletion.submit_task') as submit_task:
			deletion.delete(urls)
		elevated.assert_called_once_with(urls, to_trash=False)
		task = submit_task.call_args.args[0]
		self.assertEqual(urls, task._urls)
		self.assertIsInstance(task, _DeleteWindowsBatch)
		self.assertFalse(task._to_trash)

	def test_trash_uses_windows_batch_after_elevation_declines(self):
		urls = ['file:///a.txt', 'file:///b.txt']
		with patch('core.commands.deletion.PLATFORM', 'Windows'), \
				patch('core.commands.deletion.elevation.delete', return_value=False), \
				patch('core.commands.deletion.submit_task') as submit_task:
			deletion.trash(urls)
		task = submit_task.call_args.args[0]
		self.assertIsInstance(task, _DeleteWindowsBatch)
		self.assertTrue(task._to_trash)

	# core.trash_win needs pywin32; only Windows reaches _DeleteWindowsBatch.
	@skipUnless(PLATFORM == 'Windows', 'Windows Recycle Bin batch')
	def test_windows_batch_cancellation_records_only_urls_already_gone(self):
		urls = ['file:///a.txt', 'file:///b.txt']
		task = _DeleteWindowsBatch(urls, to_trash=True,
			on_deleted=lambda deleted: deleted_urls.extend(deleted))
		deleted_urls = []
		with patch('core.commands.deletion.PLATFORM', 'Windows'), \
				patch('core.commands.deletion.exists', side_effect=[False, True]), \
				patch('core.commands.deletion.notify_file_removed'), \
				patch('core.trash_win.delete', side_effect=Task.Canceled):
			with self.assertRaises(Task.Canceled):
				task()
		self.assertEqual(['file:///a.txt'], deleted_urls)

	# core.trash_win needs pywin32; only Windows reaches _DeleteWindowsBatch.
	@skipUnless(PLATFORM == 'Windows', 'Windows Recycle Bin batch')
	def test_partial_windows_trash_records_undo_and_removes_comments(self):
		urls = ['file:///a.txt', 'file:///b.txt']
		with patch('core.commands.deletion.PLATFORM', 'Windows'), \
				patch('core.commands.deletion.elevation.delete', return_value=False), \
				patch('core.commands.deletion.submit_task') as submit_task, \
				patch('core.commands.deletion.exists', side_effect=[False, True]), \
				patch('core.commands.deletion.notify_file_removed') as notify, \
				patch('core.commands.deletion.remove_comments',
					return_value=['comment']), \
				patch('core.commands.deletion.history.record') as record, \
				patch('core.trash_win.delete', side_effect=Task.Canceled):
			deletion.trash(urls)
			task = submit_task.call_args.args[0]
			with self.assertRaises(Task.Canceled):
				task()
		notify.assert_called_once_with('file:///a.txt')
		record.assert_called_once_with(
			TrashRecord(('file:///a.txt',), ('comment',))
		)

	def test_delete_skips_background_task_when_elevation_succeeds(self):
		with patch('core.commands.deletion.elevation.delete', return_value=True), \
				patch('core.commands.deletion.exists', return_value=False), \
				patch('core.commands.deletion.submit_task') as submit_task:
			deletion.delete(['file:///a.txt'])
		submit_task.assert_not_called()

class DescribeTest(TestCase):

	"""
	`_describe` names a single file but only counts several, and the caller
	picks the wording of the count ('these %d files' in a confirmation, the
	default '%d files' in a task title).
	"""

	def test_one_file_is_named_not_counted(self):
		self.assertEqual('a.txt', _describe([as_url('/dir/a.txt')]))
	def test_several_files_are_counted_with_the_default_template(self):
		self.assertEqual('2 files', _describe(self._urls('a', 'b')))
	def test_the_template_is_applied(self):
		self.assertEqual(
			'these 3 items',
			_describe(self._urls('a', 'b', 'c'), 'these %d items')
		)
	def test_the_template_is_ignored_for_a_single_file(self):
		self.assertEqual(
			'a', _describe(self._urls('a'), 'these %d items')
		)
	def _urls(self, *names):
		return [as_url('/dir/' + name) for name in names]
