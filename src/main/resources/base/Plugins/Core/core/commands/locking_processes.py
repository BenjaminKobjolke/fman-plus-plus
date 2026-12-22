"""Command for listing processes that lock selected local files or folders."""
from fman import DirectoryPaneCommand, NO, PLATFORM, YES, Task, submit_task
from fman.url import as_human_readable

from core.commands.util import chosen_files, is_file_url, refuse_off_windows
from core.fs.local.lock_finder import (
	end_processes, find_locking_processes, list_files
)


__all__ = ['FindLockingProcesses']

CONFIRM_FILE_COUNT = 100
TASK_TITLE = 'Finding locking processes'
COLLECTING_FILES = 'Collecting files: {:,}'
CHECKING_FILES = 'Checking {:,} files'
CONFIRM_MESSAGE = '%d files to check. This may take a while. Continue?'
PROCESS_NAME = '%s (PID %d)'
RESULT_LINE = PROCESS_NAME + ' %s'
NO_LOCKING_PROCESS_MESSAGE = (
	'No locking process found. Processes running as administrator and open '
	'folder handles (e.g. Explorer) are not visible.'
)
END_BUTTON = 'End process'
END_ALL_BUTTON = 'End all'
END_HINT = 'Ending a process discards its unsaved work.'
END_FAILED_MESSAGE = 'Could not end:\n%s'


class FindLockingProcesses(DirectoryPaneCommand):
	aliases = ('Find locking processes',)

	def is_visible(self):
		return PLATFORM == 'Windows' and is_file_url(self.pane.get_path())

	def __call__(self):
		if refuse_off_windows(self):
			return
		urls = chosen_files(self)
		if not urls:
			return
		paths = [
			as_human_readable(url) for url in urls if is_file_url(url)
		]
		submit_task(_FindLocks(paths))


class _FindLocks(Task):
	minimizable = True

	def __init__(self, paths):
		super().__init__(TASK_TITLE)
		self._paths = paths

	def __call__(self):
		def report_file_count(count):
			self.check_canceled()
			self.set_text(COLLECTING_FILES.format(count))

		files = list_files(self._paths, on_progress=report_file_count)
		if len(files) > CONFIRM_FILE_COUNT:
			message = CONFIRM_MESSAGE % len(files)
			if not (self.show_alert(message, YES | NO, YES) & YES):
				return

		self.set_size(len(files))
		self.set_text(CHECKING_FILES.format(len(files)))

		def report_check_progress(files_done):
			self.check_canceled()
			self.set_progress(files_done)

		processes = find_locking_processes(
			self._paths, files, on_progress=report_check_progress
		)
		if not processes:
			self.show_alert(NO_LOCKING_PROCESS_MESSAGE)
			return
		offer_to_end(self, processes, _process_lines(processes))


def offer_to_end_lockers(task, paths, error_message):
	"""Return False, without an alert, when no locking process is found."""
	def check_canceled(_):
		task.check_canceled()

	try:
		files = list_files(paths, on_progress=check_canceled)
		processes = find_locking_processes(
			paths, files, on_progress=check_canceled
		)
	except OSError:
		return False
	if not processes:
		return False
	names = ', '.join(
		PROCESS_NAME % (process.name, process.pid) for process in processes
	)
	offer_to_end(
		task, processes, error_message.removesuffix('.') + ' by ' + names + '.'
	)
	return True


def offer_to_end(task, processes, message):
	end_label = END_BUTTON if len(processes) == 1 else END_ALL_BUTTON
	choice = task.show_alert(
		message + '\n\n' + END_HINT, YES | NO, NO,
		button_texts={YES: end_label, NO: 'Close'},
	)
	if choice & YES:
		failed = end_processes(processes)
		if failed:
			task.show_alert(END_FAILED_MESSAGE % _process_lines(failed))


def _process_lines(processes):
	return '\n'.join(
		RESULT_LINE % (process.name, process.pid, process.reason)
		for process in processes
	)
