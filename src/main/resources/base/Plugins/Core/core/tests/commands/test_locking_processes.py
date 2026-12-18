from unittest import TestCase
from unittest.mock import patch

from fman import NO, Task, YES
from fman.url import as_url

from core.commands import FindLockingProcesses as RegisteredFindLockingProcesses
from core.commands.locking_processes import (
	CONFIRM_FILE_COUNT,
	CONFIRM_MESSAGE,
	END_ALL_BUTTON,
	END_BUTTON,
	END_FAILED_MESSAGE,
	END_HINT,
	FindLockingProcesses,
	NO_LOCKING_PROCESS_MESSAGE,
	RESULT_LINE,
	_FindLocks,
)
from core.fs.local.lock_finder import LockingProcess


class FindLockingProcessesTest(TestCase):
	def setUp(self):
		self.pane = type('Pane', (), {'get_path': lambda self: as_url(r'C:\folder')})()
		self.command = FindLockingProcesses(self.pane)
		self.assertIs(RegisteredFindLockingProcesses, FindLockingProcesses)

	def test_declining_large_selection_skips_finding_processes(self):
		files = ['file-%d.txt' % i for i in range(CONFIRM_FILE_COUNT + 1)]
		task = _FindLocks([r'C:\folder'])
		with (
			patch('core.commands.locking_processes.list_files', return_value=files),
			patch.object(task, 'show_alert', return_value=NO) as show_alert,
			patch(
				'core.commands.locking_processes.find_locking_processes'
			) as find_processes,
		):
			task()

		show_alert.assert_called_once_with(
			CONFIRM_MESSAGE % len(files), YES | NO, YES
		)
		find_processes.assert_not_called()

	def test_result_message_lists_each_process(self):
		files = [r'C:\folder\file.txt']
		processes = [
			LockingProcess(1234, 'Code.exe', 'has a file open'),
			LockingProcess(4321, 'cmd.exe', 'has its working directory inside'),
		]
		task = _FindLocks([r'C:\folder'])
		with (
			patch('core.commands.locking_processes.list_files', return_value=files),
			patch(
				'core.commands.locking_processes.find_locking_processes',
				return_value=processes,
			),
			patch.object(task, 'show_alert', return_value=NO) as show_alert,
			patch('core.commands.locking_processes.end_processes') as end,
		):
			task()

		show_alert.assert_called_once_with(
			RESULT_LINE % ('Code.exe', 1234, 'has a file open') + '\n' +
			RESULT_LINE % ('cmd.exe', 4321, 'has its working directory inside') +
			'\n\n' + END_HINT,
			YES | NO, NO,
			button_texts={YES: END_ALL_BUTTON, NO: 'Close'},
		)
		end.assert_not_called()

	def _run_with_one_process(self, answer, failed=()):
		process = LockingProcess(1234, 'Python', 'has a file open')
		task = _FindLocks([r'C:\folder\file.txt'])
		with (
			patch('core.commands.locking_processes.list_files', return_value=[
				r'C:\folder\file.txt'
			]),
			patch(
				'core.commands.locking_processes.find_locking_processes',
				return_value=[process],
			),
			patch.object(task, 'show_alert', return_value=answer) as show_alert,
			patch(
				'core.commands.locking_processes.end_processes',
				return_value=list(failed),
			) as end,
		):
			task()
		return process, show_alert, end

	def test_ending_the_listed_process(self):
		process, show_alert, end = self._run_with_one_process(YES)

		self.assertEqual(
			{YES: END_BUTTON, NO: 'Close'},
			show_alert.call_args.kwargs['button_texts'],
		)
		end.assert_called_once_with([process])
		show_alert.assert_called_once()

	def test_closing_does_not_end_the_process(self):
		_, _, end = self._run_with_one_process(NO)

		end.assert_not_called()

	def test_reports_processes_that_could_not_be_ended(self):
		failure = LockingProcess(1234, 'Python', 'has a file open')
		_, show_alert, _ = self._run_with_one_process(YES, [failure])

		show_alert.assert_called_with(
			END_FAILED_MESSAGE % (RESULT_LINE % ('Python', 1234, 'has a file open'))
		)

	def test_reports_when_no_process_is_found(self):
		task = _FindLocks([r'C:\folder'])
		with (
			patch('core.commands.locking_processes.list_files', return_value=[]),
			patch(
				'core.commands.locking_processes.find_locking_processes',
				return_value=[],
			),
			patch.object(task, 'show_alert') as show_alert,
		):
			task()

		show_alert.assert_called_once_with(NO_LOCKING_PROCESS_MESSAGE)

	def test_canceled_progress_hook_stops_before_finding_processes(self):
		task = _FindLocks([r'C:\folder'])
		task._dialog._was_canceled = True

		def list_files(paths, on_progress):
			on_progress(1)

		with (
			patch('core.commands.locking_processes.list_files', side_effect=list_files),
			patch(
				'core.commands.locking_processes.find_locking_processes'
			) as find_processes,
		):
			with self.assertRaises(Task.Canceled):
				task()

		find_processes.assert_not_called()

	def test_command_submits_a_find_locks_task(self):
		with (
			patch('core.commands.locking_processes.chosen_files', return_value=[
				as_url(r'C:\folder'), 'https://example.com/file',
			]),
			patch('core.commands.locking_processes.submit_task') as submit_task,
			patch('core.commands.util.PLATFORM', 'Windows'),
		):
			self.command()

		task = submit_task.call_args.args[0]
		self.assertIsInstance(task, _FindLocks)
		self.assertEqual([r'C:\folder'], task._paths)
