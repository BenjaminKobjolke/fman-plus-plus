"""Acquire one live status message and sample it at requested offsets."""

from dataclasses import dataclass
import time
from typing import Callable


DEFAULT_CHECKPOINTS_MS = (1000, 4000, 7500, 9000)
DEFAULT_WAIT_MS = 5000
POLL_INTERVAL_MS = 100
LATENESS_ALLOWANCE_MS = 250
STATUS_PATH = '/v1/status'


@dataclass(frozen=True)
class StatusSnapshot:
	message_id: int
	message_text: str | None
	shown_at_ms: int | None
	sampled_at_ms: int
	current_text: str
	active: bool
	visible: bool

	@classmethod
	def from_response(cls, response: object) -> 'StatusSnapshot':
		if not isinstance(response, dict):
			raise RuntimeError('The status endpoint returned a malformed snapshot.')
		message_id = response.get('message_id')
		message_text = response.get('message_text')
		shown_at_ms = response.get('shown_at_ms')
		sampled_at_ms = response.get('sampled_at_ms')
		current_text = response.get('current_text')
		active = response.get('active')
		visible = response.get('visible')
		if not _is_int(message_id) or message_id < 0 or \
			(message_text is not None and not isinstance(message_text, str)) or \
			(shown_at_ms is not None and not _is_int(shown_at_ms)) or \
			not _is_int(sampled_at_ms) or \
			not isinstance(current_text, str) or \
			not isinstance(active, bool) or not isinstance(visible, bool):
			raise RuntimeError('The status endpoint returned a malformed snapshot.')
		if message_id == 0 and (
				message_text is not None or shown_at_ms is not None):
			raise RuntimeError('The status endpoint returned a malformed snapshot.')
		if message_id > 0 and (
				not isinstance(message_text, str) or not _is_int(shown_at_ms)):
			raise RuntimeError('The status endpoint returned a malformed snapshot.')
		return cls(message_id, message_text, shown_at_ms, sampled_at_ms,
			current_text, active, visible)

	def to_dict(self) -> dict:
		return {
			'message_id': self.message_id, 'message_text': self.message_text,
			'shown_at_ms': self.shown_at_ms,
			'sampled_at_ms': self.sampled_at_ms,
			'current_text': self.current_text,
			'active': self.active, 'visible': self.visible,
		}


@dataclass(frozen=True)
class StatusCheckpoint:
	requested_ms: int
	elapsed_ms: int
	late_by_ms: int
	missed: bool
	visible: bool | None
	snapshot: StatusSnapshot

	def to_dict(self) -> dict:
		return {
			'requested_ms': self.requested_ms,
			'elapsed_ms': self.elapsed_ms,
			'late_by_ms': self.late_by_ms,
			'missed': self.missed, 'visible': self.visible,
			'snapshot': self.snapshot.to_dict(),
		}


@dataclass(frozen=True)
class StatusCheckResult:
	found: bool
	message_id: int | None
	message_text: str | None
	shown_at_ms: int | None
	checkpoints: tuple[StatusCheckpoint, ...]
	reason: str | None = None

	def to_dict(self) -> dict:
		return {
			'found': self.found, 'message_id': self.message_id,
			'message_text': self.message_text,
			'shown_at_ms': self.shown_at_ms,
			'checkpoints': [item.to_dict() for item in self.checkpoints],
			**({'reason': self.reason} if self.reason is not None else {}),
		}


def run_status_check(args: object, session: dict, api: Callable, *,
		clock: Callable[[], float] | None = None,
		sleep: Callable[[float], None] | None = None) -> StatusCheckResult:
	"""Return timed evidence for one matching message instance."""
	clock = clock or time.monotonic
	sleep = sleep or time.sleep
	selector = args.contains
	if not isinstance(selector, str) or not selector.strip():
		raise ValueError('--contains must not be empty.')
	checkpoints = tuple(args.at)
	wait_ms = args.wait
	after_id = args.after_id
	if not checkpoints or len(checkpoints) > 32 or any(
		not _is_int(item) or item < 0 or item > 60000
		for item in checkpoints) or tuple(sorted(set(checkpoints))) != checkpoints:
		raise ValueError('--at must contain 1-32 strictly increasing distinct values from 0 to 60000 ms.')
	if not _is_int(wait_ms) or not 0 <= wait_ms <= 60000:
		raise ValueError('--wait must be between 0 and 60000 ms.')
	if after_id is not None and (not _is_int(after_id) or after_id < 0):
		raise ValueError('--after-id must be nonnegative.')

	started = clock()
	deadline = started + wait_ms / 1000
	snapshot = _read_snapshot(session, api)
	while not _matches(snapshot, selector, after_id):
		remaining = deadline - clock()
		if remaining <= 0:
			return StatusCheckResult(
				False, None, None, None, (), 'timed_out')
		sleep(min(POLL_INTERVAL_MS / 1000, remaining))
		snapshot = _read_snapshot(session, api)

	target_id = snapshot.message_id
	target_text = snapshot.message_text
	shown_at_ms = snapshot.shown_at_ms
	acquired_at = clock()
	initial_elapsed = snapshot.sampled_at_ms - shown_at_ms
	if initial_elapsed < 0:
		raise RuntimeError('The status endpoint returned inconsistent monotonic timestamps.')
	results = []
	latest = snapshot
	for requested_ms in checkpoints:
		if latest.sampled_at_ms - shown_at_ms >= requested_ms:
			# Another read could only be later and turn this into a false miss.
			current = latest
		else:
			target_time = acquired_at + (requested_ms - initial_elapsed) / 1000
			if target_time > clock():
				sleep(target_time - clock())
			current = _read_snapshot(session, api)
		elapsed_ms = current.sampled_at_ms - shown_at_ms
		if elapsed_ms < 0:
			raise RuntimeError('The status endpoint returned inconsistent monotonic timestamps.')
		latest = current
		late_by_ms = max(0, elapsed_ms - requested_ms)
		missed = late_by_ms > LATENESS_ALLOWANCE_MS
		visible = None if missed else (
			current.message_id == target_id and current.active and current.visible)
		results.append(StatusCheckpoint(
			requested_ms, elapsed_ms, late_by_ms, missed, visible, current))
	return StatusCheckResult(
		True, target_id, target_text, shown_at_ms, tuple(results))


def _read_snapshot(session: dict, api: Callable) -> StatusSnapshot:
	return StatusSnapshot.from_response(api(session, 'GET', STATUS_PATH))


def _matches(snapshot: StatusSnapshot, selector: str,
		after_id: int | None) -> bool:
	return snapshot.active and snapshot.message_text is not None and \
		selector in snapshot.message_text and \
		(after_id is None or snapshot.message_id > after_id)


def _is_int(value: object) -> bool:
	return isinstance(value, int) and not isinstance(value, bool)
