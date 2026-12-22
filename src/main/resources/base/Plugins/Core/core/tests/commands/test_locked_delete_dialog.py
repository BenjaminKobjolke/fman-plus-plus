"""Regression tests for the real delete-in-use locker offer."""

from unittest import TestCase
from unittest.mock import patch

from fman import NO, Task, YES
from fman.url import as_url

from core.commands.deletion import _DeleteWindowsBatch, _is_in_use
from core.commands.locking_processes import (
	END_ALL_BUTTON, END_BUTTON, END_HINT, offer_to_end_lockers,
)
from core.fs.local.lock_finder import LockingProcess


class LockedDeleteDialogTest(TestCase):
	def _offer(self, processes, answer=NO):
		task = Task('Deleting locked.txt')
		with (
			patch('core.commands.locking_processes.list_files',
				return_value=[r'C:\locked.txt']),
			patch('core.commands.locking_processes.find_locking_processes',
				return_value=processes),
			patch.object(task, 'show_alert', return_value=answer) as alert,
			patch('core.commands.locking_processes.end_processes') as end,
		):
			result = offer_to_end_lockers(task, [r'C:\locked.txt'],
				'Error deleting locked.txt: File is in use.')
		return result, alert, end

	def test_single_locker_has_named_message_close_default_and_end_process(self):
		process = LockingProcess(1234, 'Editor.exe', 'has a file open')
		result, alert, end = self._offer([process])
		self.assertTrue(result)
		alert.assert_called_once_with(
			'Error deleting locked.txt: File is in use by Editor.exe (PID 1234).'
			'\n\n' + END_HINT,
			YES | NO, NO, button_texts={YES: END_BUTTON, NO: 'Close'},
		)
		end.assert_not_called()

	def test_multiple_lockers_offer_end_all_and_close_ends_neither(self):
		processes = [
			LockingProcess(1234, 'Editor.exe', 'has a file open'),
			LockingProcess(5678, 'Preview.exe', 'has a file open'),
		]
		result, alert, end = self._offer(processes)
		self.assertTrue(result)
		self.assertEqual({YES: END_ALL_BUTTON, NO: 'Close'},
			alert.call_args.kwargs['button_texts'])
		end.assert_not_called()

	def test_end_process_uses_the_shared_termination_function(self):
		process = LockingProcess(1234, 'Editor.exe', 'has a file open')
		task = Task('Deleting locked.txt')
		with (
			patch('core.commands.locking_processes.list_files',
				return_value=[r'C:\locked.txt']),
			patch('core.commands.locking_processes.find_locking_processes',
				return_value=[process]),
			patch.object(task, 'show_alert', return_value=YES),
			patch('core.commands.locking_processes.end_processes', return_value=[])
				as end,
		):
			self.assertTrue(offer_to_end_lockers(task, [r'C:\locked.txt'],
				'Error deleting locked.txt: File is in use.'))
		end.assert_called_once_with([process])

	def test_no_lockers_keeps_plain_alert_with_caller(self):
		task = Task('Deleting locked.txt')
		with (
			patch('core.commands.locking_processes.list_files', return_value=[]),
			patch('core.commands.locking_processes.find_locking_processes',
				return_value=[]),
			patch.object(task, 'show_alert') as alert,
		):
			self.assertFalse(offer_to_end_lockers(task, [r'C:\locked.txt'],
				'Error deleting locked.txt: File is in use.'))
		alert.assert_not_called()

	def test_ending_locker_does_not_retry_delete_in_either_mode(self):
		for to_trash in (False, True):
			with self.subTest(to_trash=to_trash):
				process = LockingProcess(1234, 'Editor.exe', 'has a file open')
				batch = _DeleteWindowsBatch(
					[as_url(r'C:\locked.txt')], to_trash, lambda _: None)
				error = OSError(5, 'Access is denied')
				error.winerror = 32
				with (
					patch('core.trash_win.delete', side_effect=error) as delete,
					patch('core.commands.deletion.exists', return_value=True),
					patch('core.commands.deletion._deleted_local_urls',
						return_value=[]),
					patch('core.commands.deletion.notify_file_removed'),
					patch('core.commands.locking_processes.list_files',
						return_value=[r'C:\locked.txt']),
					patch('core.commands.locking_processes.find_locking_processes',
						return_value=[process]),
					patch('core.commands.locking_processes.end_processes',
						return_value=[]) as end,
					patch.object(batch, 'show_alert', return_value=YES),
				):
					batch()
				delete.assert_called_once_with(
					[r'C:\locked.txt'], batch, to_trash=to_trash)
				end.assert_called_once_with([process])

	def test_signed_shell_sharing_hresult_is_recognized(self):
		error = OSError(1, 'operation failed')
		error.winerror = 0x80270027 - 2**32
		self.assertTrue(_is_in_use(error))

	def test_unrelated_delete_error_skips_lock_lookup(self):
		batch = _DeleteWindowsBatch(
			[as_url(r'C:\locked.txt')], False, lambda _: None)
		error = OSError(5, 'Access is denied')
		error.winerror = 5
		with (
			patch('core.trash_win.delete', side_effect=error),
			patch('core.commands.locking_processes.list_files') as list_files,
			patch('core.commands.locking_processes.find_locking_processes') as find,
			patch.object(batch, 'show_alert') as alert,
			patch('core.commands.deletion.exists', return_value=True),
			patch('core.commands.deletion._deleted_local_urls', return_value=[]),
			patch('core.commands.deletion.notify_file_removed'),
		):
			batch()
		list_files.assert_not_called()
		find.assert_not_called()
		alert.assert_called_once()

	def test_lock_lookup_oserror_leaves_plain_delete_alert_to_caller(self):
		task = Task('Deleting locked.txt')
		with (
			patch('core.commands.locking_processes.list_files',
				side_effect=OSError('lookup failed')),
			patch('core.commands.locking_processes.find_locking_processes') as find,
			patch.object(task, 'show_alert') as alert,
		):
			self.assertFalse(offer_to_end_lockers(task, [r'C:\locked.txt'],
				'Error deleting locked.txt: File is in use.'))
		find.assert_not_called()
		alert.assert_not_called()
