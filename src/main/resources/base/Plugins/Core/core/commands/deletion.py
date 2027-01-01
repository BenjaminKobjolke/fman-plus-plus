"""Deleting files: "Move to trash" and "Delete permanently".

Both commands ask for confirmation and then hand the work to a Task that
prepares one sub-task per URL before running any of them - so a filesystem
that cannot delete at all fails before the first file is gone. Local Windows
selections use one shell operation instead, unless the shell would change a
name and so delete the wrong item.
"Move to trash" refuses, deleting nothing, on filesystems that do not
implement `prepare_trash` - the user asked for a recoverable delete.
"""
from collections.abc import Sequence

from fman import DirectoryPane, DirectoryPaneCommand, PLATFORM, show_alert, \
	submit_task, Task, NO, YES, YES_TO_ALL
from fman import translate
from fman.localization_keys import (
	DELETE_CONFIRM, TRASH_CONFIRM, TRASH_LABEL_RECYCLE_BIN, TRASH_LABEL_TRASH,
)
from fman.fs import (
	exists, get_connection_count, get_parallel_deletes, prepare_delete,
	prepare_trash, notify_file_removed,
)
from core import elevation
from core.color_label_deletion import DeletionResult, DeletionSnapshot
from core.color_label_operations import remove_labels
from core.color_label_results import LabelSnapshot
from core.commands.folder_colors import refresh_pane_colors
from core.commands.util import NO_SELECTION
from core.commands.confirmations import CONFIRM_DELETE_PERMANENTLY, \
	CONFIRM_MOVE_TO_TRASH, is_confirm_enabled
from core.commands import show_file_comment_error
from core.transfer_workers import DONE, TransferWorkers, WorkerProgress
from core.undo_history import TrashRecord, history
from core.descript_ion import remove_comments
from core.util import is_changed_by_windows_shell
from fman.url import as_human_readable, splitscheme
from errno import EBUSY
from io import UnsupportedOperation
from os import strerror
from os.path import basename
from queue import Queue
from threading import Lock

__all__ = ['DeletePermanently', 'MoveToTrash']

_DELETE_UNSUPPORTED = 'Deleting files in {scheme} is not supported.'
_FILE_IN_USE = 'File is in use'
_FILE_IN_USE_WINDOWS_ERRORS = (
	32, 33, 0x80270027 - 2**32, 0x80270028 - 2**32,
	0x80070020 - 2**32, 0x80070021 - 2**32,
)
_TRASH_UNSUPPORTED = (
	'The {trash} is not available in {scheme}. Nothing was deleted. '
	'Use Delete permanently instead.'
)

class MoveToTrash(DirectoryPaneCommand):

	aliases = ('Delete',)

	def __call__(self, urls=None):
		if urls is None:
			urls = self.get_chosen_files()
		if not urls:
			show_alert(NO_SELECTION)
			return
		if confirm_trash(urls):
			trash(urls, pane=self.pane)
	def is_visible(self):
		return bool(self.pane.get_file_under_cursor())

# Split out of the command __call__ methods so the in-pane viewers can reuse
# their confirmation and deletion machinery (core/viewer_file_ops.py). Two
# functions per command because the viewer has to confirm first, move its
# cursor off the doomed file and only then submit - _Delete runs in the
# background, so a delete submitted before the cursor moves races the pane
# model. Deliberately not in __all__, which keeps them from being picked up as
# commands.
def confirm_trash(urls):
	if not is_confirm_enabled(CONFIRM_MOVE_TO_TRASH):
		return True
	description = _describe(urls, 'these %d files')
	trash_name = _trash_name()
	msg = \
	translate(TRASH_CONFIRM) % (description, trash_name)
	return bool(show_alert(msg, YES | NO, YES) & YES)

def confirm_delete(urls):
	if not is_confirm_enabled(CONFIRM_DELETE_PERMANENTLY):
		return True
	description = _describe(urls, 'these %d items')
	message = \
	translate(DELETE_CONFIRM) % description
	return bool(show_alert(
		message, YES | NO, YES,
		button_texts={YES: 'Delete', NO: 'Cancel'}
	) & YES)

def _trash_name():
	key = TRASH_LABEL_RECYCLE_BIN if PLATFORM == 'Windows' else TRASH_LABEL_TRASH
	return translate(key)

def trash(
	urls: Sequence[str], undoable: bool = True, *, pane: DirectoryPane | None = None
) -> None:
	_delete_items(urls, to_trash=True, record_undo=undoable, pane=pane)

def delete(urls: Sequence[str], *, pane: DirectoryPane | None = None) -> None:
	_delete_items(urls, to_trash=False, record_undo=False, pane=pane)

def _delete_items(
	urls: Sequence[str], *, to_trash: bool, record_undo: bool,
	pane: DirectoryPane | None
) -> None:
	if not urls:
		return
	before = DeletionSnapshot.capture(urls)
	using_batch = False
	try:
		shell_safe = not any(map(is_changed_by_windows_shell, urls))
		if shell_safe and elevation.delete(urls, to_trash=to_trash):
			return
		using_batch = shell_safe and _use_windows_batch(urls)
		if using_batch:
			submit_task(_DeleteWindowsBatch(urls, to_trash))
		elif to_trash:
			submit_task(_Delete(urls, prepare_trash, _TRASH_UNSUPPORTED))
		else:
			submit_task(_Delete(urls, prepare_delete))
	finally:
		result = before.completed()
		try:
			if using_batch:
				for url in result.local_urls:
					notify_file_removed(url)
		finally:
			_finish_deletion(result, record_undo, pane)

def _finish_deletion(
	result: DeletionResult, record_undo: bool, pane: DirectoryPane | None
) -> None:
	removed = remove_labels(result.removed_label_urls)
	comments = _remove_file_comments(result.local_urls)
	if record_undo and result.local_urls:
		labels = LabelSnapshot(tuple(
			label for label in removed.snapshot.labels
			if label.url in result.restorable_label_urls
		))
		history.record(TrashRecord(result.local_urls, tuple(comments), labels))
	if removed.saved and pane is not None:
		refresh_pane_colors(pane)

def _use_windows_batch(urls):
	return PLATFORM == 'Windows' and bool(urls) and all(
		splitscheme(url)[0] == 'file://' for url in urls
	)

def _remove_file_comments(urls):
	if not urls:
		return []
	try:
		return remove_comments(urls)
	except OSError as error:
		show_file_comment_error(error)
		return []

class DeletePermanently(DirectoryPaneCommand):
	def __call__(self, urls=None):
		if urls is None:
			urls = self.get_chosen_files()
		if not urls:
			show_alert(NO_SELECTION)
			return
		if confirm_delete(urls):
			delete(urls, pane=self.pane)

class _Delete(Task):
	minimizable = True

	def __init__(self, urls, prepare_fn, unsupported=_DELETE_UNSUPPORTED):
		super().__init__('Deleting ' + _describe(urls))
		self._urls = urls
		self._num_urls_prepared = 0
		self._prepare_fn = prepare_fn
		self._unsupported = unsupported
		self._tasks = []
		self._progress_lock = Lock()
		self._alert_lock = Lock()
		self._ignore_errors = False
		self._worker_count = 1
	def __call__(self):
		try:
			self._gather_tasks()
		except (UnsupportedOperation, NotImplementedError):
			failing_url = self._urls[self._num_urls_prepared]
			self.show_alert(
				self._unsupported.format(
					scheme=splitscheme(failing_url)[0], trash=_trash_name()
				)
			)
			return
		self._worker_count = get_parallel_deletes(self._urls[0])
		queue = Queue()
		for task in self._tasks:
			queue.put(task)
		queue.put(DONE)
		workers = TransferWorkers(
			self._worker_count, queue, self._run_one,
			connection_count=lambda: get_connection_count(self._urls[0])
		)
		if self._worker_count > 1:
			self.set_text(self.get_title())
			self.show_workers(workers)
		workers.start()
		workers.join()
	def _run_one(self, worker, task, is_last):
		self.check_canceled()
		progress = WorkerProgress(
			self._dialog, self._progress_lock, worker, task,
			forward_text=self._worker_count == 1
		)
		try:
			self._run_with_dialog(task, progress)
		except FileNotFoundError:
			# Perhaps the file has already been deleted.
			pass
		except OSError as e:
			with self._alert_lock:
				if self._ignore_errors:
					return True
				message = _error_message(task.get_title(), e)
				if is_last:
					self.show_alert(message)
				else:
					message += ' Do you want to continue?'
					choice = self.show_alert(message, YES | NO | YES_TO_ALL, YES)
					if choice & NO:
						return False
					if choice & YES_TO_ALL:
						self._ignore_errors = True
		finally:
			worker.title = ''
		return True
	def _gather_tasks(self):
		for url in self._urls:
			self._prepare(url, self._prepare_fn)
			self._num_urls_prepared += 1
		self.set_size(sum(t.get_size() for t in self._tasks))
	def _prepare(self, url, prepare_fn):
		url_tasks = []
		for task in prepare_fn(url):
			self.check_canceled()
			url_tasks.append(task)
			if task.get_size():
				num = len(self._tasks) + len(url_tasks)
				self.set_text('Preparing to delete {:,} files.'.format(num))
		self._tasks.extend(url_tasks)


class _DeleteWindowsBatch(Task):
	minimizable = True
	def __init__(self, urls: Sequence[str], to_trash: bool) -> None:
		super().__init__('Deleting ' + _describe(urls), size=len(urls))
		self._urls = urls
		self._to_trash = to_trash
	def __call__(self) -> None:
		from core import trash_win
		try:
			trash_win.delete(
				[as_human_readable(url) for url in self._urls], self,
				to_trash=self._to_trash,
			)
		except OSError as error:
			message = _error_message(self.get_title(), error)
			if _is_in_use(error):
				from core.commands.locking_processes import offer_to_end_lockers
				paths = [as_human_readable(url) for url in self._urls if exists(url)]
				if offer_to_end_lockers(self, paths, message):
					return
			self.show_alert(message)

def _describe(files, template='%d files'):
	if len(files) == 1:
		return basename(files[0])
	return template % len(files)


def _is_in_use(error):
	return (
		getattr(error, 'winerror', None) in _FILE_IN_USE_WINDOWS_ERRORS
		or error.errno == EBUSY
	)


def _error_message(title, error):
	message = 'Error ' + title[0].lower() + title[1:]
	reason = _FILE_IN_USE if _is_in_use(error) else error.strerror or ''
	if not reason and error.errno is not None:
		reason = strerror(error.errno)
	if reason:
		message += ': ' + reason
	return message + '.'
