from functools import partial

from core.transfer_workers import DONE, TransferWorkers, WorkerProgress
from core.file_tree_gathering import FileTreeGathering, describe_error
from fman import Task, OK, YES, NO
from fman.url import basename, dirname, as_human_readable
from queue import Queue
from threading import Lock, Thread
from urllib.parse import urlparse
from core.color_label_results import MoveResult
from core.move_rollback import MoveRollback
from core.transfer_completion import TransferCompletion
from core.read_only_overwrite import ReadOnlyOverwrite
from core.skipped_errors import SkippedErrors
from core.failed_transfers import FailedTransfers
from fman.impl.task import ChildProgressDialog

import fman.fs

class _RetryProgressDialog(ChildProgressDialog):
	def __init__(self, parent):
		super().__init__(parent)
		self._progress = 0
	def set_progress(self, progress):
		self._progress = progress
	def get_progress(self):
		return self._progress

class FileTreeOperation(FileTreeGathering, Task):
	minimizable = True
	progress_in_bytes = True

	def __init__(
		self, descr_verb, files, dest_dir, dest_name=None, fs=fman.fs,
		on_files_done=None, summary=None
	):
		if dest_name and len(files) > 1:
			raise ValueError(
				'Destination name can only be given when there is one file.'
			)
		super().__init__(self._get_title(descr_verb, files))
		self._files = files
		self._dest_dir = dest_dir
		self._descr_verb = descr_verb
		self._dest_name = dest_name
		self._fs = fs
		self._src_dir = dirname(files[0])
		self._queue = Queue()
		self._gather_aborted = False
		self._gather_canceled = False
		self._ended_early = False
		self._gather_exception = None
		self._stop_gathering = False
		# Overwrite prompts come from the gathering thread, error prompts from
		# the transferring one. A second modal would open inside the first.
		self._alert_lock = Lock()
		# Workers add to the total size and progress at the same time. Never
		# held by the GUI thread, so set_size(...) may wait for it.
		self._progress_lock = Lock()
		self._worker_count = 1
		self._cannot_move_to_self_shown = False
		self._conflict_policy = None
		self._read_only_overwrite = ReadOnlyOverwrite()
		self._reserved_dests = set()
		self.renamed_dests = {}
		self._ignore_exceptions = False
		self._completion = TransferCompletion(
			on_files_done or (lambda urls: None)
		)
		self._skipped_errors = SkippedErrors()
		self._failed_transfers = FailedTransfers()
		self._summary = summary
	def _transfer(self, src, dest):
		raise NotImplementedError()
	def _failure_text(self, task, error):
		title = task.get_title()
		message = 'Error ' + title[0].lower() + title[1:]
		return '%s (%s).' % (message, describe_error(error))
	def _prepare_transfer(self, src, dest):
		raise NotImplementedError()
	def _prepare_transfer_batch(self, transfers):
		raise NotImplementedError()
	def _can_transfer_samefile(self):
		raise NotImplementedError()
	def _does_postprocess_directory(self):
		return False
	def _postprocess_directory(self, src_dir_path):
		return None
	def _get_worker_count(self):
		return self._fs.get_parallel_transfers(
			self._files[0], self._get_dest_dir_url()
		)
	def _get_connection_count(self):
		# A filesystem hook counts a whole server, so do not ask twice for one.
		urls = {
			urlparse(url)[:2]: url
			for url in (self._files[0], self._get_dest_dir_url())
		}
		counts = [
			self._fs.get_connection_count(url) for url in urls.values()
		]
		counts = [count for count in counts if count is not None]
		return sum(counts) if counts else None
	def __call__(self):
		try:
			# Gathering walks the whole tree first, which on a remote file system
			# takes long. So it runs on its own thread while the workers already
			# transfer the files found so far.
			self.set_text('Gathering files...')
			gatherer = Thread(target=self._gather_in_background, daemon=True)
			gatherer.start()
			try:
				self._run_gathered_tasks()
			finally:
				self._stop_gathering = True
				gatherer.join()
			if self._gather_exception is not None:
				raise self._gather_exception
			if not (
				self._gather_aborted or self._gather_canceled or
				self._gather_exception or self._dialog.was_canceled()
			):
				if not self._retry_failed() and self._summary:
					self._summary.mark_incomplete()
		except BaseException:
			if self._summary:
				self._summary.mark_incomplete()
			raise
		finally:
			if self._summary and (
				self._gather_aborted or self._gather_canceled or
				self._gather_exception or self._ended_early or
				self._dialog.was_canceled()
			):
				self._summary.mark_incomplete()
			text = self._skipped_errors.report(self.get_title())
			if text:
				self.show_alert(text, OK, OK)
	def _gather_in_background(self):
		try:
			gathered = self._gather_files()
			self._gather_aborted = not gathered
			if gathered:
				self._dialog.mark_size_final()
		except Task.Canceled:
			self._gather_canceled = True
		except Exception as e:
			self._gather_exception = e
		finally:
			self._queue.put(DONE)
	def _run_gathered_tasks(self):
		self._worker_count = self._get_worker_count()
		workers = TransferWorkers(
			self._worker_count, self._queue, self._run_one,
			should_stop=lambda: self._gather_aborted,
			connection_count=self._get_connection_count
		)
		if self._worker_count > 1:
			# The worker rows show the files, so this keeps the overall title.
			self.set_text(self.get_title())
			self.show_workers(workers)
		workers.start()
		workers.join()
	# Retried tasks must be safe to run twice. A file that fails once and then
	# succeeds remains incomplete for TransferCompletion, so on_files_done is not
	# called.
	def _retry_failed(self):
		failures = self._failed_transfers.take()
		unresolved = False
		while failures:
			# Qt can omit the Yes label when this retry prompt is shown again.
			answer = self.show_alert(
				self._failed_transfers.message(self.get_title(), failures),
				YES | NO, YES,
				button_texts={YES: 'Yes', NO: 'No'}
			)
			if not answer & YES:
				unresolved = True
				break
			for task, _failure in failures:
				self.check_canceled()
				progress = _RetryProgressDialog(self._dialog)
				try:
					self._run_with_dialog(task, progress)
				except (OSError, IOError) as e:
					self._failed_transfers.record(
						task, self._failure_text(task, e)
					)
				else:
					self._on_task_done(task)
			failures = self._failed_transfers.take()
		return not unresolved and not failures
	def _run_one(self, worker, task, is_last):
		# When the transfers end early, the walk must stop too: the other
		# workers wait for its end of the queue.
		try:
			keep_going = self._transfer_one(worker, task, is_last)
		except BaseException:
			self._stop_gathering = True
			raise
		if not keep_going:
			self._stop_gathering = True
		return keep_going
	def _transfer_one(self, worker, task, is_last):
		self.check_canceled()
		size = task.get_size()
		progress = WorkerProgress(
			self._dialog, self._progress_lock, worker, task,
			forward_text=self._worker_count == 1
		)
		try:
			self._run_with_dialog(task, progress)
		except (OSError, IOError) as e:
			self._completion.task_finished(task, False)
			self._failed_transfers.record(task, self._failure_text(task, e))
			progress.set_progress(size)
		else:
			self._completion.task_finished(task, True)
			self._on_task_done(task)
		finally:
			worker.title = ''
		return True
	def _on_task_done(self, task):
		pass

class CopyFiles(FileTreeOperation):
	def __init__(self, *super_args, **super_kwargs):
		super().__init__('copy', *super_args, **super_kwargs)
	def _transfer(self, src, dest):
		self._fs.copy(src, dest)
	def _can_transfer_samefile(self):
		# Can never copy to the same file.
		return False
	def _prepare_transfer(self, src, dest):
		return self._fs.prepare_copy(src, dest)
	def _prepare_transfer_batch(self, transfers):
		return self._fs.prepare_copy_batch(transfers)

class MoveFiles(FileTreeOperation):
	def __init__(self, *super_args, **super_kwargs):
		super().__init__('move', *super_args, **super_kwargs)
		self._rollback = MoveRollback()
	def __call__(self):
		dest_dir = self._get_dest_dir_url()
		if not self._fs.exists(dest_dir):
			self._rollback.add_new_destination(dest_dir)
		try:
			super().__call__()
		except BaseException:
			self._run_rollback()
			raise
		if self._ended_early or self._gather_aborted or self._gather_canceled:
			self._run_rollback()
	def completed_moves(self) -> tuple[MoveResult, ...]:
		return self._rollback.completed_moves()
	def _run_with_dialog(self, subtask, dialog):
		run = partial(super()._run_with_dialog, subtask, dialog)
		self._rollback.run_task(self._fs, subtask, run)
	def _run_rollback(self):
		if self._summary:
			self._summary.mark_incomplete()
		self.set_text('Moving files back...')
		failed_urls = self._rollback.run(self._fs)
		if failed_urls:
			failed_names = [as_human_readable(url) for url in failed_urls[:10]]
			message = 'Could not move these files back:\n' + '\n'.join(failed_names)
			remaining = len(failed_urls) - len(failed_names)
			if remaining:
				message += '\n... and %d more.' % remaining
			self.show_alert(message)
	def _transfer(self, src, dest):
		self._fs.move(src, dest)
	def _can_transfer_samefile(self):
		# May be able to move to the same file on case insensitive file systems.
		# Consider a/ and A/: They are the "same" file yet it does make sense to
		# rename one to the other.
		return True
	def _prepare_transfer(self, src, dest):
		if self._fs.is_dir(src) and not self._fs.exists(dest):
			self._rollback.add_new_destination(dest)
		return self._fs.prepare_move(src, dest)
	def _prepare_transfer_batch(self, transfers):
		return self._fs.prepare_move_batch(transfers)
	def _does_postprocess_directory(self):
		return True
	def _postprocess_directory(self, src_dir_path):
		result = Task(
			'Postprocessing ' + basename(src_dir_path),
			fn=self._do_postprocess_directory, args=(src_dir_path,)
		)
		# The directory is only empty once the moves out of it are done.
		result.waits_for_earlier_tasks = True
		return result
	def _do_postprocess_directory(self, src_dir_path):
		self._rollback.finish_merge(
			self._fs, src_dir_path, self._get_dest_url(src_dir_path)
		)
