"""Release exactly one held fixture request and observe its sync result."""

from argparse import Namespace
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING

from fman_impl_loader import load_driver_sync_names
from global_hotkey_models import Outcome
from sync_fixture import locked_fixture_control, write_fixture_control
from sync_result_check_args import SYNC_RESULT_CHECK, ResultMode, SyncResultOptions
from sync_result_evidence import (
	SyncObservation, observe_dialog, observe_status,
)
from sync_result_models import CheckStopped, SyncCheckResult

if TYPE_CHECKING:
	from tools.create_media.DemoAccount.demo_account.driver_sync_names import (
		SyncCommandEvent, SyncControl, SyncRuntimeState,
	)


_names = load_driver_sync_names()
_CONTROL_READ_SECONDS = 1
_START = 'start'
_END = 'end'


def run_sync_result_check(
	options: SyncResultOptions, session: dict, api: Callable,
) -> SyncCheckResult:
	"""Observe a palette invocation already paused at the named fixture hold."""
	observation = SyncObservation(session, api, monotonic, sleep)
	result = SyncCheckResult(options)
	try:
		_accept_and_release(observation, result)
		if options.expect is ResultMode.STATUS:
			observe_status(observation, result)
		else:
			observe_dialog(observation, result)
	except CheckStopped as stop:
		result.status, result.reason = stop.outcome, str(stop)
	except (OSError, ValueError):
		result.reason = 'Could not read or update the sync fixture files.'
	except RuntimeError as error:
		result.reason = str(error)
	else:
		result.status = Outcome.PASSED
	return result


def cli_error_response(args: Namespace | None, error: Exception) -> dict[str, object]:
	"""Give the sync check a verdict even when session selection fails."""
	if args is not None and args.action == SYNC_RESULT_CHECK:
		result = SyncCheckResult(SyncResultOptions.from_args(args))
		result.reason = 'The requested driver session could not be opened.'
		return result.to_dict()
	return {'error': str(error)}


def _accept_and_release(observation: SyncObservation, result: SyncCheckResult) -> None:
	options = result.options
	with locked_fixture_control(observation.session, options.session_id) as path:
		deadline = observation.clock() + _CONTROL_READ_SECONDS
		state = observation.state(deadline)
		result.identify(state)
		control = _read_control(observation, path, state.start_id, deadline)
		invocation = _held_invocation(options, state, control)
		result.accept(invocation, state)
		try:
			result.baseline = observation.status(deadline)
			if observation.dialog(deadline) is not None:
				raise CheckStopped('An unrelated dialog was open before release.')
		finally:
			before_release = _release(observation, path, state, control)
		if (before_release.commands != state.commands
				or len(before_release.dialogs) != result.dialog_count):
			raise CheckStopped('Sync or dialog evidence changed before release.')


def _held_invocation(
	options: SyncResultOptions, state: 'SyncRuntimeState', control: 'SyncControl',
) -> 'SyncCommandEvent':
	hold = control.hold
	if (hold is None or hold.request_id != options.hold_id
			or hold.target is not options.target or state.hold_id != options.hold_id
			or state.hold is not _names.SyncHoldPhase.HELD):
		raise CheckStopped('The requested hold and target are not currently held.')
	if state.startup is None:
		raise CheckStopped('The fixture has not observed completed startup sync.')
	finished = {event.invocation for event in state.commands if event.phase == _END}
	running = [event for event in state.commands
		if event.phase == _START and event.invocation not in finished]
	command = 'Sync' + options.target.value.capitalize()
	if len(running) != 1 or running[0].command != command:
		raise CheckStopped('Could not identify one running sync for the held request.')
	return running[0]


def _read_control(
	observation: SyncObservation, path: Path, start_id: str, deadline: float,
) -> 'SyncControl':
	return observation.read_fixture(
		lambda: _names.SyncControl.read(path, start_id), deadline)


def _release(
	observation: SyncObservation, path: Path,
	accepted: 'SyncRuntimeState', original: 'SyncControl',
) -> 'SyncRuntimeState':
	# Re-read while still holding the control lock. Restart replaces the start ID
	# independently, and only the old start may consume a release written for it.
	deadline = observation.clock() + _CONTROL_READ_SECONDS
	state = observation.state(deadline)
	if (state.start_id != accepted.start_id or state.pid != accepted.pid
			or state.hold_id != accepted.hold_id
			or state.hold is not _names.SyncHoldPhase.HELD):
		raise CheckStopped('The accepted hold changed before it could be released.')
	control = _read_control(observation, path, state.start_id, deadline)
	if control.hold != original.hold:
		raise CheckStopped('The fixture control changed before release.')
	write_fixture_control(path, replace(control, hold=None))
	return state
