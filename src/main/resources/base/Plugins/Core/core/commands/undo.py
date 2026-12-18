"""Undo the latest supported file operation from this fman session."""

from core import elevation
from core.commands.deletion import confirm_trash, trash
from core.commands import show_file_comment_error
from core.commands.tabs import ReopenClosedTab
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

	def _undo_trash(self, record):
		if PLATFORM not in ('Windows', 'Mac'):
			show_alert(_TRASH_UNSUPPORTED)
			return
		failures = []
		last_restored_url = None
		restored_urls = []
		for url in record.urls:
			try:
				entry = find_entry(url)
				if entry is None:
					raise FileNotFoundError(
						'No matching Recycle Bin entry' if PLATFORM == 'Windows'
						else 'Not found in the Trash'
					)
				restore_entry(entry)
				notify_file_added(url)
				last_restored_url = url
				restored_urls.append(url)
			except OSError as error:
				failures.append(_failure(url, error))
		if last_restored_url is not None:
			_place_cursor_at(self.pane, last_restored_url)
		try:
			restore_comments(tuple(
				comment for comment in record.comments
				if comment[0] in restored_urls
			))
		except OSError as error:
			_show_comment_error(error)
		if failures:
			show_alert('Some items could not be restored:\n' + '\n'.join(failures))

	def _undo_moves(self, record):
		failures = []
		for src_url, dst_url in record.urls:
			try:
				if exists(src_url) and not samefile(src_url, dst_url):
					raise FileExistsError('The original location is occupied')
				if not exists(dst_url):
					raise FileNotFoundError('The moved file no longer exists')
				if elevation.move(
					[dst_url], dirname(src_url), basename(src_url)
				):
					_move_comment_back(dst_url, src_url)
				else:
					submit_task(_MoveBack(dst_url, src_url))
				_place_cursor_at(self.pane, src_url)
			except OSError as error:
				failures.append(_failure(dst_url, error))
		if failures:
			show_alert('Some items could not be moved back:\n' + '\n'.join(failures))

	def _undo_copy(self, record):
		urls = [dst_url for _, dst_url in record.urls if exists(dst_url)]
		if not urls:
			return
		if confirm_trash(urls):
			trash(urls, undoable=False)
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


class _MoveBack(Task):
	def __init__(self, src_url, dst_url):
		self._src_url = src_url
		self._dst_url = dst_url
		super().__init__('Moving ' + basename(src_url) + ' back')

	def __call__(self):
		tasks = list(prepare_move(self._src_url, self._dst_url))
		self.set_size(sum(task.get_size() for task in tasks))
		for task in tasks:
			self.check_canceled()
			self.run(task)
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
