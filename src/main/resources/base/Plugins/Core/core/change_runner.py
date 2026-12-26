"""Apply a confirmed Describe changes plan through Core file operations."""

import errno
import os
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PureWindowsPath

import fman.fs
from core.change_planner import ChangePlan, PlannedChange, ordered_moves
from core.color_label_results import MoveKind, MoveResult
from core.commands import show_file_comment_error
from core.commands.deletion import trash
from core.commands.folder_colors import follow_move_colors
from core.described_changes import ChangeOperationType
from core.descript_ion import copy_comments, move_comments
from core.move_rollback import MoveRollback, _case_only_rename
from core.undo_history import CopyRecord, MoveRecord, history, record_transfer
from fman import DirectoryPane, Task, submit_task
from fman.fs import prepare_copy, prepare_move
from fman.url import as_os_path, dirname


_MOVES = (ChangeOperationType.RENAME, ChangeOperationType.MOVE)
_TEMPORARY_NAME_WARNING = 'Some items still have temporary names. Undo restores them.'


@dataclass(frozen=True)
class ApplyChangesResult:
	"""What remains after applying a confirmed plan."""

	failed_step: PlannedChange | None = None
	error: OSError | None = None
	unrun_steps: tuple[PlannedChange, ...] = ()
	canceled: bool = False
	temporary_urls: tuple[str, ...] = ()
	rollback_failures: tuple[str, ...] = ()

	@property
	def temporary_name_warning(self) -> str | None:
		return _TEMPORARY_NAME_WARNING if self.temporary_urls else None


def apply_changes(pane: DirectoryPane, plan: ChangePlan) -> ApplyChangesResult:
	"""Run the accepted steps and keep the work that completed undoable."""
	task = _ApplyTransfers(plan)
	if task.moves:
		sources = tuple(step.source_url for step in task.moves)
		with follow_move_colors(pane, sources, lambda: tuple(task.move_results)):
			submit_task(task)
	elif task.copies:
		submit_task(task)
	if task.error is None and not task.canceled:
		_trash_changes(pane, task)
	return task.result()


class _ApplyTransfers(Task):
	"""Run prepared local transfers in order and track completed work."""

	def __init__(self, plan: ChangePlan) -> None:
		super().__init__('Applying file changes')
		self.plan = plan
		self.copies = tuple(
			step for step in plan.steps
			if step.operation.type is ChangeOperationType.COPY
		)
		self.moves = tuple(step for step in plan.steps if step.operation.type in _MOVES)
		self.current_step: PlannedChange | None = None
		self.completed_steps: set[PlannedChange] = set()
		self.moved_pairs: list[tuple[str, str]] = []
		self.move_results: list[MoveResult] = []
		self.temporary_urls: dict[str, None] = {}
		self.rollback_failures: list[str] = []
		self.error: OSError | None = None
		self.canceled = False

	def __call__(self) -> None:
		try:
			self._run_copies()
			self._run_moves()
			self.check_canceled()
		except Task.Canceled:
			self.canceled = True
		except OSError as error:
			self.error = error

	def result(self) -> ApplyChangesResult:
		failed_step = self.current_step if self.error is not None else None
		return ApplyChangesResult(
			failed_step=failed_step,
			error=self.error,
			unrun_steps=tuple(
				step for step in self.plan.steps
				if step not in self.completed_steps and step is not failed_step
			),
			canceled=self.canceled,
			temporary_urls=tuple(self.temporary_urls),
			rollback_failures=tuple(self.rollback_failures),
		)

	def _run_copies(self) -> None:
		attempted = []
		try:
			for step in self.copies:
				self.current_step = step
				source, target = step.source_url, step.target_url
				assert target is not None
				tasks = self._prepare_tasks(prepare_copy, source, target, step)
				for index, task in enumerate(tasks):
					if index == 0:
						attempted.append((source, target))
					self.run(task)
				self.completed_steps.add(step)
				copy_comments(((source, target),))
		finally:
			record_transfer(CopyRecord, attempted, (), _exists)

	def _run_moves(self) -> None:
		by_source = {step.source_url: step for step in self.moves}
		by_target = {step.target_url: step for step in self.moves}
		try:
			for source, target in ordered_moves(self.plan, _exists):
				final_step = by_target.get(target)
				step = final_step or by_source[source]
				self.current_step = step
				self._move(source, target, step)
				if final_step is None:
					self.temporary_urls[target] = None
				else:
					self.temporary_urls.pop(source, None)
					self.completed_steps.add(final_step)
				move_comments(((source, target),))
		finally:
			# Undo needs the actual hops in reverse order, even after a stop.
			history.record(MoveRecord(tuple(reversed(self.moved_pairs))))

	def _move(self, source: str, target: str, step: PlannedChange) -> None:
		rollback = MoveRollback()
		try:
			tasks = self._prepare_tasks(prepare_move, source, target, step)
			for index, task in enumerate(tasks):
				rollback.run_task(fman.fs, task, partial(self.run, task))
				if index == 0 and task.blocks_later_tasks:
					# A cross-device move creates the root before moving any children.
					rollback.add_new_destination(target)
			if _exists(source) and not _case_only_rename(source, target):
				raise OSError('The move did not remove the source')
		except (OSError, Task.Canceled):
			self.rollback_failures.extend(rollback.run(fman.fs))
			survivors = rollback.completed_moves()
			self.move_results.extend(survivors)
			pairs = tuple(
				(result.source, result.destination) for result in survivors
				if result.kind in (MoveKind.ITEM, MoveKind.TREE, MoveKind.REPLACE_FILE)
			)
			self.moved_pairs.extend(pairs)
			for pair in pairs:
				try:
					move_comments((pair,))
				except OSError as error:
					# The move's own error or cancellation must stay the outcome.
					show_file_comment_error(error)
			raise
		self.move_results.extend(rollback.completed_moves())
		self.moved_pairs.append((source, target))

	def _prepare_tasks(
		self, prepare: Callable[[str, str], Iterable[Task]], source: str, target: str,
		step: PlannedChange,
	) -> Iterator[Task]:
		self.check_canceled()
		_check_target(step, source, target)
		fman.fs.makedirs(dirname(target), exist_ok=True)
		for index, task in enumerate(prepare(source, target)):
			self.check_canceled()
			self.set_size(self.get_size() + task.get_size())
			if index == 0:
				# Preparing the first task may take long enough for a target to appear.
				_check_target(step, source, target)
			yield task


def _trash_changes(pane: DirectoryPane, task: _ApplyTransfers) -> None:
	deletes = tuple(
		step for step in task.plan.steps
		if step.operation.type is ChangeOperationType.DELETE
	)
	if not deletes:
		return
	try:
		trash(tuple(step.source_url for step in deletes), pane=pane)
	except Task.Canceled:
		task.canceled = True
	except OSError as error:
		task.error = error
	remaining = tuple(step for step in deletes if _exists(step.source_url))
	task.completed_steps.update(step for step in deletes if step not in remaining)
	if task.error is not None:
		task.current_step = (remaining or deletes)[0]


def _exists(url: str) -> bool:
	return os.path.lexists(as_os_path(url))


def _check_target(step: PlannedChange, source: str, target: str) -> None:
	path = Path(as_os_path(target))
	moving = step.operation.type in _MOVES
	if _exists(target) and not (moving and _case_only_rename(source, target)):
		raise FileExistsError(errno.EEXIST, 'The target already exists', str(path))
	if target != step.target_url:
		# Temporary hops are siblings of their source.
		return
	assert step.operation.target is not None
	parts = PureWindowsPath(step.operation.target).parts
	root = path.parents[len(parts) - 1].resolve()
	parent = path.parent.resolve()
	if not parent.is_relative_to(root):
		raise OSError('The target is outside the chosen folder')
	if parent.is_relative_to(Path(as_os_path(step.source_url)).resolve()):
		raise OSError('The target is inside its own source')
