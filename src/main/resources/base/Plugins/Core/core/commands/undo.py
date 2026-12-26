"""Undo the latest supported file operation from this fman session."""

from functools import partial

import fman.fs

from core import elevation
from core.color_label_deletion import restored_labels
from core.color_label_operations import restore_labels
from core.color_label_results import LabelPath, MoveResult
from core.commands.deletion import confirm_trash, trash
from core.commands import show_file_comment_error
from core.commands.folder_colors import follow_move_colors, refresh_pane_colors
from core.commands.tabs import ReopenClosedTab
from core.move_rollback import MoveRollback
from core.undo_history import (
	CopyRecord, MoveRecord, RenameRecord, TabCloseRecord, TrashRecord, history
)
from core.descript_ion import move_comments, restore_comments
from fman import (
	DirectoryPaneCommand, PLATFORM, Task, show_alert,
	submit_task,
)
if PLATFORM == 'Mac':
	from core.trash_mac import find_entry, restore_entry
else:
	from core.recycle_bin import find_entry, restore_entry
from fman.fs import exists, notify_file_added, prepare_move, samefile
from fman.url import basename, dirname


__all__ = ['Undo']

_NOTHING_TO_UNDO = 'Nothing to undo.'
_TRASH_UNSUPPORTED = (
	'Restoring from the Trash is only supported on Windows and macOS. '
	'Nothing was restored.'
)


class Undo(DirectoryPaneCommand):
	def __call__(self):
		record = _pop_actionable()
		if record is None:
			show_alert(_NOTHING_TO_UNDO)
		elif isinstance(record, TrashRecord):
			self._undo_trash(record)
		elif isinstance(record, (MoveRecord, RenameRecord)):
			self._undo_moves(record)
		elif isinstance(record, CopyRecord):
			self._undo_copy(record)
		elif isinstance(record, TabCloseRecord):
			self._undo_tab_close(record)

	def _undo_tab_close(self, record):
		ReopenClosedTab(record.pane)()

	def _undo_trash(self, record: TrashRecord) -> None:
		if PLATFORM not in ('Windows', 'Mac'):
			show_alert(_TRASH_UNSUPPORTED)
			return
		failures = []
		restored_urls: list[str] = []
		try:
			for url in record.urls:
				failures.extend(_restore_from_trash(url, restored_urls))
		finally:
			if restore_labels(restored_labels(record.labels, restored_urls)):
				refresh_pane_colors(self.pane)
		if restored_urls:
			_place_cursor_at(self.pane, restored_urls[-1])
		try:
			restore_comments(tuple(
				comment for comment in record.comments
				if comment[0] in restored_urls
			))
		except OSError as error:
			_show_comment_error(error)
		if failures:
			show_alert('Some items could not be restored:\n' + '\n'.join(failures))

	def _undo_moves(self, record: MoveRecord | RenameRecord) -> None:
		failures = []
		completed: list[MoveResult] = []
		moved_urls = tuple(moved for _, moved in record.urls)
		with follow_move_colors(self.pane, moved_urls, lambda: tuple(completed)):
			for original, moved in record.urls:
				try:
					if restored := _move_back(moved, original, completed):
						_place_cursor_at(self.pane, restored)
				except OSError as error:
					failures.append(_failure(moved, error))
		if failures:
			show_alert('Some items could not be moved back:\n' + '\n'.join(failures))

	def _undo_copy(self, record):
		urls = [dst_url for _, dst_url in record.urls if exists(dst_url)]
		if not urls:
			return
		if confirm_trash(urls):
			trash(urls, undoable=False, pane=self.pane)
		else:
			history.record(record)


def _pop_actionable():
	# A loop, not recursion: the history is unbounded, so stale records can pile up.
	record = history.pop()
	while isinstance(record, TabCloseRecord) and not _is_reopenable(record):
		record = history.pop()
	return record


def _is_reopenable(record):
	# Ctrl+Shift+T may already have reopened this tab.
	return record.pane._widget.get_tabs().last_closed is record.closed


def _restore_from_trash(url: str, restored_urls: list[str]) -> list[str]:
	"""Add the URL to `restored_urls` once it is back; return the failures."""
	failures = []
	previous_count = len(restored_urls)
	try:
		if (entry := find_entry(url)) is None:
			raise FileNotFoundError(
				'No matching Recycle Bin entry' if PLATFORM == 'Windows'
				else 'Not found in the Trash'
			)
		restore_entry(entry, on_restored=partial(restored_urls.append, url))
	except OSError as error:
		failures.append(_failure(url, error))
	if len(restored_urls) > previous_count:
		try:
			notify_file_added(url)
		except OSError as error:
			failures.append(_failure(url, error))
	return failures


def _move_back(moved: str, original: str, completed: list[MoveResult]) -> str | None:
	if exists(original) and not samefile(original, moved):
		raise FileExistsError('The original location is occupied')
	if not exists(moved):
		raise FileNotFoundError('The moved file no longer exists')
	elevated_results: list[MoveResult] = []
	try:
		handled = elevation.move(
			[moved], dirname(original), basename(original),
			on_completed=elevated_results.extend
		)
	finally:
		completed.extend(elevated_results)
	if handled:
		source = LabelPath.from_url(moved).key
		for result in elevated_results:
			if LabelPath.from_url(result.source).key == source:
				_move_comment_back(moved, result.destination)
				return result.destination
		return None

	task = _MoveBack(moved, original)
	try:
		submit_task(task)
	finally:
		completed.extend(task.moves.completed_moves())
	return original if task.finished else None


class _MoveBack(Task):
	def __init__(self, src_url: str, dst_url: str) -> None:
		self._src_url = src_url
		self._dst_url = dst_url
		self.moves = MoveRollback()
		self.finished = False
		super().__init__('Moving ' + basename(src_url) + ' back')

	def __call__(self) -> None:
		tasks = list(prepare_move(self._src_url, self._dst_url))
		self.set_size(sum(task.get_size() for task in tasks))
		for task in tasks:
			self.check_canceled()
			self.moves.run_task(fman.fs, task, partial(self.run, task))
		self.finished = True
		_move_comment_back(self._src_url, self._dst_url)


def _move_comment_back(src_url, dst_url):
	try:
		move_comments(((src_url, dst_url),))
	except OSError as error:
		_show_comment_error(error)


def _show_comment_error(error):
	show_file_comment_error(error)


def _failure(url, error):
	name = basename(url)
	reason = getattr(error, 'strerror', None) or str(error)
	return '{}: {}'.format(name, reason)


def _place_cursor_at(pane, url):
	try:
		pane.place_cursor_at(url)
	except ValueError:
		pass
