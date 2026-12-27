"""Apply launch-time cleanup limits and describe deferred stale sessions."""

from collections.abc import Callable
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
from time import monotonic

from cleanup_stages import CleanupLimits, CleanupResult, CleanupStage, CleanupStageError
from session_cleanup import SessionCleanup
from session_cleanup_diagnostics import cleanup_error_response, cleanup_session_fields
from session_cleanup_lock import SessionCleanupBusy
from session_folder import WINDOWS_SHARING_ERRORS, session_folder_missing


_LAUNCH_RECYCLE_SECONDS = 5
_WARNINGS_FIELD = 'cleanup_warnings'


@dataclass(frozen=True)
class LaunchCleanupPolicy:
	"""Seconds of Recycle Bin work shared by all stale sessions in one launch."""

	recycle_bin_seconds: float = _LAUNCH_RECYCLE_SECONDS


class _RecycleDeferred(RuntimeError):
	"""The allowance was exhausted before this session could be cleaned."""


@dataclass(frozen=True)
class CleanupWarning:
	"""Incomplete cleanup of one stale session that can safely wait."""

	session_id: str
	result: CleanupResult
	message: str

	def to_dict(self) -> dict[str, object]:
		return {'session_id': self.session_id, 'message': self.message,
			**cleanup_session_fields(self.session_id, self.result)}


@dataclass(frozen=True)
class StaleSweepResult:
	"""Deferred cleanup to include in a launch response."""

	warnings: tuple[CleanupWarning, ...] = ()

	def add_to(self, payload: dict) -> dict:
		if not self.warnings:
			return payload
		return {**payload, _WARNINGS_FIELD: [item.to_dict() for item in self.warnings]}

	def start(self, launch: Callable[[], dict]) -> dict:
		try:
			session = launch()
		except (OSError, ValueError, RuntimeError) as error:
			if self.warnings:
				raise LaunchStartError(error, self) from error
			raise
		return self.add_to(session)


class LaunchStartError(RuntimeError):
	"""A new session failed after the sweep had already deferred cleanup."""

	def __init__(self, error: Exception, sweep: StaleSweepResult) -> None:
		self.error = error
		self.sweep = sweep
		super().__init__(str(error))


class LaunchSweepError(CleanupStageError):
	"""A stale session needs recovery before a new launch can proceed."""

	def __init__(self, session_id: str, error: CleanupStageError,
			sweep: StaleSweepResult) -> None:
		super().__init__(error.result, error.detail,
			worker_stopped=error.worker_stopped, winerror=error.winerror)
		self.session_id = session_id
		self.sweep = sweep

	def response(self) -> dict:
		recovery = ('Resolve the cleanup failure, then run retry_command '
			'with the same TEMP/TMP.')
		if self.worker_stopped is False:
			recovery = ('Confirm the cleanup worker has exited, then run retry_command '
				'with the same TEMP/TMP.')
		return self.sweep.add_to({'error': str(self), 'recovery': recovery,
			'cleanup_session_id': self.session_id,
			**cleanup_session_fields(self.session_id, self.result)})


class StaleSweep:
	"""Track actual Recycle Bin time and recovery decisions across one sweep."""

	def __init__(self, policy: LaunchCleanupPolicy | None) -> None:
		self._remaining = None if policy is None else policy.recycle_bin_seconds
		self._warnings: list[CleanupWarning] = []

	def result(self) -> StaleSweepResult:
		return StaleSweepResult(tuple(self._warnings))

	def limit(self, limits: CleanupLimits) -> CleanupLimits:
		if self._remaining is None:
			return limits
		if self._remaining <= 0:
			raise _RecycleDeferred()
		return replace(limits, recycle_bin_seconds=min(
			limits.recycle_bin_seconds, self._remaining))

	def charge(self, result: CleanupResult) -> None:
		if self._remaining is not None and result.stage is CleanupStage.RECYCLE_BIN:
			self._remaining -= result.elapsed_seconds

	def reap(self, root: Path, close: Callable[[], SessionCleanup]) -> None:
		started = monotonic()
		try:
			close()
		except (json.JSONDecodeError, SessionCleanupBusy):
			return
		except _RecycleDeferred:
			self._warnings.append(CleanupWarning(root.name,
				CleanupResult(CleanupStage.RECYCLE_BIN, 0),
				'Deferred because the launch Recycle Bin allowance was exhausted.'))
		except CleanupStageError as error:
			self._stage_failed(root.name, error)
		except (OSError, RuntimeError, ValueError) as error:
			if isinstance(error, FileNotFoundError) and session_folder_missing(root):
				return
			if isinstance(error, RuntimeError) and isinstance(
					error.__cause__, (json.JSONDecodeError, PermissionError)):
				return
			if self._remaining is None:
				raise
			failure = CleanupStageError.since(CleanupStage.SESSION_METADATA, started,
				'could not verify session ownership or update its cleanup state')
			raise LaunchSweepError(root.name, failure, self.result()) from error

	def _stage_failed(self, session_id: str, error: CleanupStageError) -> None:
		if self._remaining is None:
			if (error.result.stage is CleanupStage.SESSION_DIRECTORY
					and isinstance(error.__cause__, PermissionError)):
				return
			raise error
		stage = error.result.stage
		can_defer = stage is CleanupStage.RECYCLE_BIN or (
			stage is CleanupStage.SESSION_DIRECTORY
			and error.winerror in WINDOWS_SHARING_ERRORS)
		if (can_defer and error.worker_stopped is True
				and error.retry_record_saved is True):
			self._warnings.append(CleanupWarning(session_id, error.result, str(error)))
			return
		raise LaunchSweepError(session_id, error, self.result()) from error


def emit_driver_failure(error: Exception, fallback: Callable[[Exception], dict], *,
		cli: bool) -> int:
	"""Emit one response even when multiprocessing cannot join a worker at exit."""
	sweep = StaleSweepResult()
	if isinstance(error, LaunchStartError):
		error, sweep = error.error, error.sweep
	if isinstance(error, LaunchSweepError):
		response = error.response()
	elif isinstance(error, CleanupStageError):
		response = cleanup_error_response(error)
	else:
		response = fallback(error)
	print(json.dumps(sweep.add_to(response)), flush=True)
	if cli and isinstance(error, CleanupStageError) and error.worker_stopped is False:
		# Multiprocessing's exit handler would otherwise repeat an unbounded join.
		os._exit(1)
	return 1
