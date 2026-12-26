"""Collect actual rename and move destinations reported by Windows file operations."""
from dataclasses import dataclass
from os import lstat
from os.path import basename, dirname, isdir, join, lexists
from typing import Protocol

import pythoncom
from win32com.server.policy import DesignatedWrapPolicy
from win32com.shell import shell, shellcon
from winerror import S_OK

from core.color_label_results import LabelPath, MoveKind, MoveResult, is_directory_link
from fman.url import as_os_path, as_url


_COMPLETED = (S_OK, shellcon.COPYENGINE_S_DONT_PROCESS_CHILDREN)
_DEFERRED_DIRECTORIES = (
	shellcon.COPYENGINE_S_NOT_HANDLED, shellcon.COPYENGINE_S_MERGE
)


class _ShellItem(Protocol):
	def GetDisplayName(self, kind: int) -> str: ...


@dataclass(frozen=True)
class _BeforeMove:
	is_tree: bool
	existing_target: tuple[str, ...] | None


@dataclass(frozen=True)
class _Completion:
	result: MoveResult
	wait_for_source_removal: bool


class ShellMoveResults(DesignatedWrapPolicy):
	"""Observe the shell operation without changing its conflict or error decisions."""

	_com_interfaces_ = [shell.IID_IFileOperationProgressSink]
	_public_methods_ = [
		'StartOperations', 'FinishOperations', 'UpdateProgress',
		'ResetTimer', 'PauseTimer', 'ResumeTimer',
		'PreRenameItem', 'PostRenameItem', 'PreMoveItem', 'PostMoveItem',
		'PreCopyItem', 'PostCopyItem', 'PreDeleteItem', 'PostDeleteItem',
		'PreNewItem', 'PostNewItem',
	]

	def __init__(self) -> None:
		self._wrap_(self)
		self._before: dict[tuple[str, ...], _BeforeMove] = {}
		self._completions: list[_Completion] = []

	def wrap_for_shell(self) -> object:
		return pythoncom.WrapObject(self, shell.IID_IFileOperationProgressSink)

	def completed_moves(self) -> tuple[MoveResult, ...]:
		return tuple(
			entry.result for entry in self._completions
			if not entry.wait_for_source_removal or _source_removed(entry.result.source)
		)

	def PreRenameItem(self, _flags: int, item: _ShellItem, name: str) -> None:
		if source := _item_path(item):
			self._remember(source, dirname(source), name)

	def PostRenameItem(
		self, _flags: int, item: _ShellItem, _name: str,
		status: int, new_item: _ShellItem | None
	) -> None:
		self._record(item, status, new_item)

	def PreMoveItem(
		self, _flags: int, item: _ShellItem, folder: _ShellItem, name: str | None
	) -> None:
		source, target_dir = _item_path(item), _item_path(folder)
		if source and target_dir:
			self._remember(source, target_dir, name or basename(source))

	def PostMoveItem(
		self, _flags: int, item: _ShellItem, _folder: _ShellItem,
		_name: str | None, status: int, new_item: _ShellItem | None
	) -> None:
		self._record(item, status, new_item)

	def _remember(self, source: str, folder: str, name: str) -> None:
		source_url = as_url(source)
		source_key = LabelPath.from_url(source_url).key
		is_tree = isdir(as_os_path(source_url)) and not _is_link(source_url)
		target_url = as_url(join(folder, name))
		target_key = LabelPath.from_url(target_url).key
		target_exists = isdir if is_tree else lexists
		existing_target = None
		if target_key != source_key and target_exists(as_os_path(target_url)):
			existing_target = target_key
		self._before[source_key] = _BeforeMove(is_tree, existing_target)

	def _record(
		self, item: _ShellItem, status: int, new_item: _ShellItem | None
	) -> None:
		source = _item_path(item)
		if not source:
			return
		source_url = as_url(source)
		source_key = LabelPath.from_url(source_url).key
		before = self._before.pop(source_key, None)
		if before is None:
			return
		# A merge root can report NOT_HANDLED as the shell starts visiting its
		# children. The root only departs if the shell subsequently removes it.
		deferred = before.is_tree and status in _DEFERRED_DIRECTORIES
		if not deferred and status not in _COMPLETED:
			return
		destination = _item_path(new_item)
		if not destination:
			return
		destination_url = as_url(destination)
		target_key = LabelPath.from_url(destination_url).key
		kind = _move_kind(before, target_key)
		wait_for_source = deferred or kind is MoveKind.MERGE
		result = MoveResult(source_url, destination_url, kind)
		self._completions.append(_Completion(result, wait_for_source))

	def _ignore(self, *_args: object) -> None:
		pass

	StartOperations = FinishOperations = UpdateProgress = _ignore
	ResetTimer = PauseTimer = ResumeTimer = _ignore
	PreCopyItem = PostCopyItem = PreDeleteItem = PostDeleteItem = _ignore
	PreNewItem = PostNewItem = _ignore


def _item_path(item: _ShellItem | None) -> str | None:
	if item is not None:
		try:
			return item.GetDisplayName(shellcon.SIGDN_FILESYSPATH)
		except pythoncom.com_error:
			# Some shell items have no filesystem path. Let the shell continue.
			pass
	return None


def _is_link(url: str) -> bool:
	try:
		return is_directory_link(url)
	except OSError:
		return True


def _source_removed(source: str) -> bool:
	try:
		lstat(as_os_path(source))
	except FileNotFoundError:
		return True
	except OSError:
		pass
	return False


def _move_kind(before: _BeforeMove, target: tuple[str, ...]) -> MoveKind:
	same_target = before.existing_target == target
	if before.is_tree:
		return MoveKind.MERGE if same_target else MoveKind.TREE
	return MoveKind.REPLACE_FILE if same_target else MoveKind.ITEM
