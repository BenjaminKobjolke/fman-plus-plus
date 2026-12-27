"""Deadlines and results for cleanup of one disposable driver session."""

from collections.abc import Callable
from ctypes import Structure, c_bool, c_int
from dataclasses import dataclass, replace
from enum import StrEnum
from errno import EACCES, EIO
from functools import partial
from math import isfinite
import multiprocessing
from multiprocessing.process import BaseProcess
import os
from pathlib import Path
from time import monotonic

from recycle_cleanup import RecycleCleanupError, RecycleOperation, cleanup_session
from session_folder import remove_session_folder


@dataclass(frozen=True)
class CleanupLimits:
	"""Stage deadlines and the separate grace period for each worker stop signal."""

	drive_unmap_seconds: float = 5
	recycle_bin_seconds: float = 90
	session_directory_seconds: float = 30
	worker_stop_seconds: float = 1

	def __post_init__(self) -> None:
		limits = (self.drive_unmap_seconds, self.recycle_bin_seconds,
			self.session_directory_seconds, self.worker_stop_seconds)
		if not all(isfinite(limit) and limit > 0 for limit in limits):
			raise ValueError('Cleanup limits must be finite and positive.')


DEFAULT_CLEANUP_LIMITS = CleanupLimits()


class CleanupStage(StrEnum):
	"""Names shared by cleanup operations and their diagnostics."""

	FMAN_PROCESS = 'fman process shutdown'
	VIRTUAL_PHONE = 'virtual phone shutdown'
	DRIVE_UNMAP = 'drive unmapping'
	SESSION_METADATA = 'session metadata validation'
	RECYCLE_BIN = 'Recycle Bin cleanup'
	SESSION_DIRECTORY = 'session directory removal'


@dataclass(frozen=True)
class CleanupResult:
	"""Timing, completed Recycle Bin removals and any native failure code."""

	stage: CleanupStage
	elapsed_seconds: float
	removed_entries: int = 0
	winerror: int | None = None


class CleanupStageError(RuntimeError):
	"""A stage failed with the available timing and progress."""

	def __init__(self, result: CleanupResult, detail: str, *,
			worker_stopped: bool | None = None) -> None:
		self.result = result
		self.detail = detail
		self.worker_stopped = worker_stopped
		self.retry_record_saved = False
		super().__init__(f'{result.stage} {detail} after {result.elapsed_seconds:.2f}s')

	@property
	def winerror(self) -> int | None:
		return self.result.winerror

	@classmethod
	def since(cls, stage: CleanupStage, started: float,
			detail: str) -> 'CleanupStageError':
		return cls(CleanupResult(stage, monotonic() - started), detail)


class _WorkerProgress(Structure):
	removed_entries: int
	error_number: int
	winerror: int
	recycle_operation: int
	finished: bool
	_fields_ = [
		('removed_entries', c_int), ('error_number', c_int), ('winerror', c_int),
		('recycle_operation', c_int), ('finished', c_bool),
	]

	def record_removed(self, count: int) -> None:
		self.removed_entries = count

	def record_error(self, error: Exception) -> None:
		fallback = EACCES if isinstance(error, PermissionError) else EIO
		self.error_number = getattr(error, 'errno', None) or fallback
		self.winerror = getattr(error, 'winerror', None) or 0

	def raise_failure(self, result: CleanupResult) -> None:
		if not self.error_number:
			return
		cause = OSError(self.error_number, os.strerror(self.error_number))
		winerror = self.winerror or None
		numeric = f', WinError {winerror}' if winerror is not None else ''
		match self.recycle_operation:
			case RecycleOperation.ENUMERATE:
				action = 'enumeration failed'
			case RecycleOperation.REMOVE_ENTRY:
				action = 'owned entry removal failed'
			case _:
				action = 'failed'
		detail = f'{action} ({cause.strerror}{numeric})'
		raise CleanupStageError(replace(result, winerror=winerror), detail,
			worker_stopped=True) from cause


_RecycleCleanup = Callable[[Path, Callable[[int], None]], int]
_DirectoryCleanup = Callable[[Path], None]
_WorkerOperation = Callable[[Path, _WorkerProgress], None]


def _clean_recycle_bin(root: Path, progress: _WorkerProgress, *,
		recycle: _RecycleCleanup) -> None:
	try:
		progress.removed_entries = recycle(root, progress.record_removed)
	except RecycleCleanupError as error:
		progress.recycle_operation = error.operation
		progress.record_error(error.cause)
	except OSError as error:
		progress.recycle_operation = RecycleOperation.ENUMERATE
		progress.record_error(error)


def _remove_directory(root: Path, _progress: _WorkerProgress, *,
		remove: _DirectoryCleanup) -> None:
	remove(root)


def _execute_worker(operation: _WorkerOperation, root: Path,
		progress: _WorkerProgress) -> None:
	try:
		operation(root, progress)
	except OSError as error:
		progress.record_error(error)
	except Exception:
		# The CLI reports a named stage failure without a worker traceback or paths.
		raise SystemExit(1) from None
	progress.finished = True


def _stop_worker(process: BaseProcess, grace: float) -> None:
	for signal in (process.terminate, process.kill):
		try:
			signal()
		except OSError:
			# The worker may have exited between the timeout and the signal.
			pass
		process.join(grace)
		if process.exitcode is not None:
			return


def _wait_for_worker(process: BaseProcess, deadline: float,
		grace: float) -> tuple[bool, int | None]:
	try:
		process.join(max(0, deadline - monotonic()))
		timed_out = process.exitcode is None
	finally:
		if process.exitcode is None:
			_stop_worker(process, grace)
		exit_code = process.exitcode
		if exit_code is not None:
			process.close()
	return timed_out, exit_code


class CleanupStages:
	"""Run each potentially blocking filesystem operation in its own process."""

	def __init__(self, limits: CleanupLimits = DEFAULT_CLEANUP_LIMITS, *,
			recycle: _RecycleCleanup = cleanup_session,
			remove: _DirectoryCleanup = remove_session_folder) -> None:
		self._limits = limits
		self._recycle = recycle
		self._remove = remove

	def clean_recycle_bin(self, session_root: Path) -> CleanupResult:
		return self._run_worker(session_root, CleanupStage.RECYCLE_BIN,
			self._limits.recycle_bin_seconds,
			partial(_clean_recycle_bin, recycle=self._recycle))

	def remove_session_directory(self, session_root: Path) -> CleanupResult:
		return self._run_worker(session_root, CleanupStage.SESSION_DIRECTORY,
			self._limits.session_directory_seconds,
			partial(_remove_directory, remove=self._remove))

	def _run_worker(self, root: Path, stage: CleanupStage, timeout: float,
			operation: _WorkerOperation) -> CleanupResult:
		started = monotonic()
		context = multiprocessing.get_context('spawn')
		# A killed child cannot hold a lock or strand a partial message on this buffer.
		progress = context.RawValue(_WorkerProgress)
		process = context.Process(target=_execute_worker,
			args=(operation, root, progress))
		try:
			process.start()
		except (OSError, RuntimeError) as error:
			process.close()
			result = CleanupResult(stage, monotonic() - started)
			raise CleanupStageError(result, 'could not start its worker') from error
		timed_out, exit_code = _wait_for_worker(
			process, started + timeout, self._limits.worker_stop_seconds)
		result = CleanupResult(stage, monotonic() - started, progress.removed_entries)
		if exit_code is None:
			raise CleanupStageError(result, 'timed out and could not stop its worker',
				worker_stopped=False)
		if timed_out:
			raise CleanupStageError(result, 'timed out', worker_stopped=True)
		if exit_code:
			raise CleanupStageError(result, f'worker crashed (exit code {exit_code})',
				worker_stopped=True)
		if not progress.finished:
			raise CleanupStageError(result, 'worker exited without completing cleanup',
				worker_stopped=True)
		progress.raise_failure(result)
		return result
