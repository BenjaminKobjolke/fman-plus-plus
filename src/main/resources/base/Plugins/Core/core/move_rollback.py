"""Track confirmed moves and reconcile them with a stopped transfer's rollback."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import Enum, auto
from threading import Lock
from typing import Protocol

from core.color_label_results import LabelPath, MoveKind, MoveResult, is_directory_link
from fman import Task
from fman.url import as_os_path, dirname, join, splitscheme

import errno
import os


class _MoveFileSystem(Protocol):
	def delete(self, path: str) -> None: ...
	def exists(self, path: str) -> bool: ...
	def is_dir(self, path: str) -> bool: ...
	def iterdir(self, path: str) -> Iterable[str]: ...
	def makedirs(self, path: str, exist_ok: bool = True) -> None: ...
	def move(self, source: str, destination: str) -> None: ...
	def notify_file_removed(self, path: str) -> None: ...


class _RestoreAction(Enum):
	MOVE_BACK = auto()
	RECREATE_SOURCE = auto()
	KEEP = auto()


@dataclass(frozen=True)
class _CompletedMove:
	result: MoveResult
	restore: _RestoreAction = _RestoreAction.MOVE_BACK


class MoveRollback:

	def __init__(self) -> None:
		self._moves: list[_CompletedMove] = []
		self._new_destinations: set[str] = set()
		self._lock = Lock()
		self._dest_locks: dict[tuple[str, ...], Lock] = {}

	def run_task(
		self, fs: _MoveFileSystem, task: Task, run: Callable[[], None]
	) -> None:
		moved_urls = getattr(task, 'moved_urls', None)
		if moved_urls is None:
			try:
				run()
			finally:
				self._record_partial_results(task)
			return
		source, destination = moved_urls
		# A retry must classify the destination again. Workers writing the same
		# path must record their moves in the order they replace it.
		key = LabelPath.from_url(destination).key
		with self._lock:
			lock = self._dest_locks.setdefault(key, Lock())
		with lock:
			kind = _classify_move(fs, source, destination)
			run()
			self.record(task, kind)

	def record(self, task: Task, kind: MoveKind = MoveKind.ITEM) -> None:
		urls = getattr(task, 'moved_urls', None)
		if urls is not None:
			with self._lock:
				self._moves.append(_CompletedMove(MoveResult(*urls, kind)))

	def _record_removed_directory(self, result: MoveResult) -> None:
		with self._lock:
			self._moves.append(_CompletedMove(result, _RestoreAction.RECREATE_SOURCE))

	def finish_merge(self, fs: _MoveFileSystem, source: str, destination: str) -> None:
		path = _path_for_fs(fs, source)
		if next(iter(fs.iterdir(path)), None) is not None:
			return
		try:
			fs.delete(path)
		except OSError:
			return
		self._record_removed_directory(MoveResult(source, destination, MoveKind.MERGE))

	def _record_partial_results(self, task: Task) -> None:
		removed = getattr(task, 'removed_directory_urls', None)
		if removed is not None:
			self._record_removed_directory(MoveResult(*removed))
		confirmed = getattr(task, 'confirmed_moves', ())
		if confirmed:
			with self._lock:
				self._moves.extend(
					_CompletedMove(result, _RestoreAction.KEEP) for result in confirmed
				)

	def completed_moves(self) -> tuple[MoveResult, ...]:
		with self._lock:
			return tuple(move.result for move in self._moves)

	def add_new_destination(self, url: str) -> None:
		with self._lock:
			self._new_destinations.add(url)

	def run(self, fs: _MoveFileSystem) -> list[str]:
		with self._lock:
			moves = self._moves[::-1]
			self._moves.clear()
			new_destinations = sorted(
				self._new_destinations, key=lambda url: url.count('/'),
				reverse=True
			)
			self._new_destinations.clear()
		failed_urls = []
		survivors = []
		replaced = set()
		for move in moves:
			result = move.result
			target = LabelPath.from_url(result.destination).key
			if target in replaced:
				# This file was destroyed by a later move in the same transfer.
				failed_urls.append(result.destination)
				survivors.append(_kept_result(result, MoveKind.LOST_SOURCE))
				continue
			if result.kind is MoveKind.REPLACE_FILE:
				replaced.add(target)
			if move.restore is _RestoreAction.KEEP:
				survivors.append(move)
				continue
			try:
				restored = _restore(fs, move)
			except OSError:
				restored = False
			if not restored:
				failed_urls.append(result.destination)
				if _known_to_exist(fs, result.destination):
					survivors.append(move)
					continue
			if result.kind is MoveKind.REPLACE_FILE:
				# Moving the incoming file back does not recover the old file.
				survivors.append(_kept_result(result, MoveKind.CLEAR_DESTINATION))
		protected = {
			LabelPath.from_url(move.result.destination).key for move in survivors
		}
		for destination_url in new_destinations:
			_remove_empty_directories(fs, destination_url, failed_urls, protected)
		with self._lock:
			self._moves.extend(reversed(survivors))
		return failed_urls


def _kept_result(result: MoveResult, kind: MoveKind) -> _CompletedMove:
	return _CompletedMove(replace(result, kind=kind), _RestoreAction.KEEP)


def _classify_move(fs, source, destination):
	try:
		if fs.is_dir(_path_for_fs(fs, source)) and not _is_local_link(source):
			return MoveKind.TREE
	except OSError:
		# Leave source errors to the move task's existing retry path.
		pass
	if _known_to_exist(fs, destination) and not _case_only_rename(source, destination):
		return MoveKind.REPLACE_FILE
	return MoveKind.ITEM


def _restore(fs, move):
	result = move.result
	source_path = _path_for_fs(fs, result.source)
	if move.restore is _RestoreAction.RECREATE_SOURCE:
		fs.makedirs(source_path, exist_ok=True)
		return True
	if _entry_exists(fs, result.source) and not _case_only_rename(
		result.source, result.destination
	):
		return False
	fs.makedirs(_path_for_fs(fs, dirname(result.source)), exist_ok=True)
	fs.move(result.destination, result.source)
	return True


def _entry_exists(fs, url):
	if splitscheme(url)[0] == 'file://':
		# Broken links are entries too, including during rollback.
		return os.path.lexists(as_os_path(url))
	return fs.exists(_path_for_fs(fs, url))


def _known_to_exist(fs, url):
	try:
		return _entry_exists(fs, url)
	except OSError:
		return False


def _is_local_link(url):
	return splitscheme(url)[0] == 'file://' and is_directory_link(url)


def _case_only_rename(source, destination):
	if source == destination or source.lower() != destination.lower():
		return False
	if splitscheme(source)[0] != 'file://':
		return False
	try:
		source_stat = os.lstat(as_os_path(source))
		dest_stat = os.lstat(as_os_path(destination))
	except OSError:
		return False
	return bool(source_stat.st_ino) and os.path.samestat(source_stat, dest_stat)


def _remove_empty_directories(fs, url, failed_urls, protected):
	if splitscheme(url)[0] != 'file://' or LabelPath.from_url(url).key in protected:
		return
	path = _path_for_fs(fs, url)
	if is_directory_link(url):
		return
	try:
		if not fs.is_dir(path):
			return
		for name in fs.iterdir(path):
			_remove_empty_directories(fs, join(url, name), failed_urls, protected)
		# rmdir is atomic with respect to the empty check; recursive delete could
		# remove a file another process added after the directory was inspected.
		os.rmdir(as_os_path(url))
	except FileNotFoundError:
		return
	except OSError as error:
		if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
			failed_urls.append(url)
	else:
		fs.notify_file_removed(path)


def _path_for_fs(fs, url):
	return splitscheme(url)[1] if getattr(fs, 'scheme', None) else url
