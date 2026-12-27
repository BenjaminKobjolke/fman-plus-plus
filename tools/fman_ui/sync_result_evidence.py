"""Correlate live status and dialog evidence with one released sync invocation."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TypeVar, TYPE_CHECKING
from urllib.error import URLError

from fman_impl_loader import load_driver_sync_names
from global_hotkey_models import Outcome
from paced_typing_readout import DIALOG_PATH
from status_check import (
	LATENESS_ALLOWANCE_MS, POLL_INTERVAL_MS, STATUS_PATH, StatusCheckpoint,
	StatusCheckResult, StatusSampler, StatusSnapshot, matches_status,
)
from sync_fixture import read_confirmed_state
from sync_result_check_args import SYNC_STATUS_OFFSETS_MS, SyncResultOptions
from sync_result_models import CheckStopped, DialogReadout, SyncCheckResult

if TYPE_CHECKING:
	from tools.create_media.DemoAccount.demo_account.driver_sync_names import (
		SyncRuntimeState,
	)


_names = load_driver_sync_names()
_REQUEST_TIMEOUT = .5
_REQUEST_ATTEMPT_SECONDS = LATENESS_ALLOWANCE_MS / 2000
_READ_RETRY_SECONDS = .01
_FILE_SHARING_ERRORS = frozenset((5, 32, 33))
_POLL_SECONDS = POLL_INTERVAL_MS / 1000
_T = TypeVar('_T')


@dataclass(frozen=True)
class SyncObservation:
	"""Bound HTTP requests and fixture reads using the same observation clock."""

	session: dict
	api: Callable
	clock: Callable[[], float]
	sleep: Callable[[float], None]

	def status(self, deadline: float) -> StatusSnapshot:
		return StatusSnapshot.from_response(self._get(STATUS_PATH, deadline))

	def dialog(self, deadline: float) -> DialogReadout | None:
		return DialogReadout.from_response(self._get(DIALOG_PATH, deadline))

	def state(self, deadline: float) -> 'SyncRuntimeState':
		try:
			return self.read_fixture(
				lambda: read_confirmed_state(self.session), deadline)
		except CheckStopped:
			raise
		except RuntimeError as error:
			raise CheckStopped(
				'Could not confirm the session, start and PID in fixture state.',
			) from error

	def read_fixture(self, read: Callable[[], _T], deadline: float) -> _T:
		while self.clock() < deadline:
			try:
				value = read()
			except PermissionError as error:
				if getattr(error, 'winerror', None) not in _FILE_SHARING_ERRORS:
					raise
				self.pause(deadline, _READ_RETRY_SECONDS)
			else:
				if self.clock() <= deadline:
					return value
				break
		raise CheckStopped('A fixture file could not be read before the deadline.')

	def pause(self, deadline: float, interval: float = _POLL_SECONDS) -> None:
		remaining = deadline - self.clock()
		if remaining > 0:
			self.sleep(min(remaining, interval))

	def _get(self, path: str, deadline: float) -> object:
		read_deadline = min(deadline, self.clock() + _REQUEST_TIMEOUT)
		if self.clock() >= read_deadline:
			raise CheckStopped(f'{path} was not observed before the deadline.')
		while True:
			try:
				response = self.api(self.session, 'GET', path,
					timeout=min(read_deadline - self.clock(), _REQUEST_ATTEMPT_SECONDS))
			except (OSError, RuntimeError, ValueError) as error:
				cause = error.reason if isinstance(error, URLError) else error
				if _transient_read_error(cause):
					self.pause(read_deadline, _READ_RETRY_SECONDS)
					if self.clock() < read_deadline:
						continue
				raise CheckStopped(f'Could not read {path} from the confirmed fman '
					f'process ({type(cause).__name__}).') from error
			if self.clock() > deadline:
				raise CheckStopped(f'{path} was not observed before the deadline.')
			return response


def _transient_read_error(cause: object) -> bool:
	if isinstance(cause, PermissionError):
		return getattr(cause, 'winerror', None) in _FILE_SHARING_ERRORS
	return isinstance(
		cause, (TimeoutError, ConnectionResetError, ConnectionAbortedError))


def observe_status(observation: SyncObservation, result: SyncCheckResult) -> None:
	"""Acquire, sample at the fixed offsets, and confirm the worker ended."""
	baseline = result.baseline
	assert baseline is not None
	options = result.options
	acquisition_deadline = observation.clock() + options.wait_ms / 1000
	sampling_deadline = acquisition_deadline + (
		SYNC_STATUS_OFFSETS_MS[-1] + LATENESS_ALLOWANCE_MS) / 1000 + _REQUEST_TIMEOUT
	result.timing = StatusCheckResult.from_samples(None, ())

	def read_candidate() -> StatusSnapshot:
		snapshot = observation.status(acquisition_deadline)
		if not matches_status(snapshot, options.contains, baseline.message_id):
			_reject_unexpected_dialog(observation, result, acquisition_deadline)
		return snapshot

	acquisition = StatusSampler(read_candidate, observation.clock, observation.sleep)
	snapshot = acquisition.acquire(options.contains, baseline.message_id,
		acquisition_deadline)
	if snapshot is None or observation.clock() > acquisition_deadline:
		raise CheckStopped('No newer matching live result status was acquired.')

	sampler = replace(acquisition, read=lambda: observation.status(sampling_deadline))
	samples: list[StatusCheckpoint] = []
	try:
		samples.extend(sampler.samples(snapshot, SYNC_STATUS_OFFSETS_MS,
			require_on_time=True))
	finally:
		result.timing = StatusCheckResult.from_samples(snapshot, tuple(samples))
	state = _correlate(observation, result, sampling_deadline)
	if any(point.missed or not _same_message(snapshot, point.snapshot)
			for point in samples):
		raise CheckStopped('A sample was late or the result message was replaced.')
	if state.hold is not _names.SyncHoldPhase.RELEASED:
		raise CheckStopped('The fixture did not confirm release of the held request.')
	if len(state.dialogs) != result.dialog_count:
		raise CheckStopped('Dialog history changed during the timed status samples.')
	if not all(point.visible for point in samples[:-1]) or samples[-1].snapshot.active:
		raise CheckStopped('The status visibility or clearing time was incorrect.',
			Outcome.FAILED)
	_await_command_end(observation, result, sampling_deadline)


def _await_command_end(
	observation: SyncObservation, result: SyncCheckResult, deadline: float,
) -> None:
	while not result.command_ended and observation.clock() < deadline:
		observation.pause(deadline)
		if observation.clock() < deadline:
			_correlate(observation, result, deadline)
	if not result.command_ended:
		raise CheckStopped('The held sync command did not finish during observation.')


def observe_dialog(observation: SyncObservation, result: SyncCheckResult) -> None:
	"""Confirm a new result dialog against the live UI and leave it open."""
	baseline = result.baseline
	assert baseline is not None
	options = result.options
	deadline = observation.clock() + options.wait_ms / 1000
	while observation.clock() < deadline:
		dialog = observation.dialog(deadline)
		state = _correlate(observation, result, deadline)
		if dialog is not None and _new_dialog(result, state, dialog):
			result.dialog = dialog
			status = observation.status(deadline)
			result.dialog_status = status
			if observation.dialog(deadline) == dialog:
				state = _correlate(observation, result, deadline)
				if _new_dialog(result, state, dialog):
					_verify_dialog(options, baseline, status, dialog)
					return
		elif (dialog is None and result.command_ended
				and state.hold is _names.SyncHoldPhase.RELEASED):
			status = observation.status(deadline)
			if matches_status(status, options.contains, baseline.message_id):
				result.dialog_status = status
				raise CheckStopped('The sync showed a status instead of a dialog.',
					Outcome.FAILED)
		observation.pause(deadline)
	raise CheckStopped('No new matching live sync dialog was confirmed.')


def _verify_dialog(
	options: SyncResultOptions, baseline: StatusSnapshot, status: StatusSnapshot,
	dialog: DialogReadout,
) -> None:
	if not _same_message(baseline, status) or not baseline.active:
		raise CheckStopped('Could not track the starting status through the dialog.')
	if options.contains not in dialog.text:
		raise CheckStopped('The result dialog did not contain the expected text.',
			Outcome.FAILED)
	if status.active:
		raise CheckStopped('The starting status was still active with the dialog open.',
			Outcome.FAILED)


def _reject_unexpected_dialog(
	observation: SyncObservation, result: SyncCheckResult, deadline: float,
) -> None:
	state = _correlate(observation, result, deadline)
	if len(state.dialogs) > result.dialog_count:
		dialog = observation.dialog(deadline)
		if dialog is not None and _new_dialog(result, state, dialog):
			result.dialog = dialog
			if result.options.contains not in dialog.text:
				raise CheckStopped('An unexpected dialog interrupted status sampling.')
			raise CheckStopped('The sync opened a dialog instead of a status result.',
				Outcome.FAILED)


def _new_dialog(
	result: SyncCheckResult, state: 'SyncRuntimeState', dialog: DialogReadout,
) -> bool:
	events = state.dialogs[result.dialog_count:]
	if len(events) > 1:
		raise CheckStopped('Multiple new dialogs could be associated with the sync.')
	return (len(events) == 1
		and state.hold is _names.SyncHoldPhase.RELEASED and dialog.matches(events[0]))


def _correlate(
	observation: SyncObservation, result: SyncCheckResult, deadline: float,
) -> 'SyncRuntimeState':
	state = observation.state(deadline)
	identity = result.identity
	if (state.start_id != identity.start_id or state.pid != identity.pid
			or state.hold_id != identity.hold_id or state.hold not in (
				_names.SyncHoldPhase.HELD, _names.SyncHoldPhase.RELEASED)):
		raise CheckStopped('The accepted sync hold or process identity changed.')
	if not any(event.phase == 'start' and event.invocation == identity.invocation
			for event in state.commands):
		raise CheckStopped('The accepted invocation is missing from fixture state.')
	later = [event for event in state.commands
		if event.sequence > result.command_sequence]
	if any(event.phase == 'start' for event in later):
		raise CheckStopped('Another sync command started during observation.')
	result.command_ended = any(event.phase == 'end'
		and event.invocation == identity.invocation for event in later)
	return state


def _same_message(first: StatusSnapshot, other: StatusSnapshot) -> bool:
	return (first.message_id, first.shown_at_ms, first.message_text) == (
		other.message_id, other.shown_at_ms, other.message_text)
