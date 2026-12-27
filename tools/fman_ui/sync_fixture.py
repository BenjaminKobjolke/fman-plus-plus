"""Stage, read and control the private DemoAccount sync fixture."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, replace
import os
from pathlib import Path
from shutil import copytree, ignore_patterns
from time import monotonic, sleep
from typing import Any, TYPE_CHECKING
from urllib.error import URLError
from uuid import uuid4

from atomic_files import write_json_atomic
from fman_impl_loader import DEMO_ACCOUNT_PACKAGE, load_driver_sync_names
from global_hotkey_models import CheckStop
from global_hotkey_windows import CheckLock
from session_select import driver_sessions_root
from sync_fixture_args import (
	SYNC_FIXTURE_HOLD, SYNC_FIXTURE_PREPARE, SYNC_FIXTURE_RELEASE, SYNC_FIXTURE_STATE,
)

if TYPE_CHECKING:
	from dispatch import _Call
	from tools.create_media.DemoAccount.demo_account.driver_sync_names import (
		SyncControl, SyncRuntimeState,
	)


_names = load_driver_sync_names()
SYNC_FIXTURE = 'sync_fixture'
_START_ID = 'sync_fixture_start_id'
_START_TIMEOUT_S = 10
_STATE_POLL_INTERVAL_S = .1
_PREPARATION_TIMEOUT_S = 15
_CONTROL_WRITE_ATTEMPTS = 20
_CONTROL_BUSY = 'Another sync fixture control command is running.'


class _StatePending(RuntimeError):
	"""The current fman process has yet to publish its fixture state."""


def stage_sync_fixture(session: dict[str, Any], repository_root: Path) -> None:
	"""Install the plugin in this session's profile before starting fman."""
	profile = _owned_profile(session)
	template = repository_root / DEMO_ACCOUNT_PACKAGE
	if not (template / '__init__.py').is_file():
		raise FileNotFoundError('Sync fixture DemoAccount plugin template is missing.')
	target = profile / _names.SYNC_PLUGIN_DIRECTORY
	if target.resolve() != target:
		raise RuntimeError('Sync fixture plugin path leaves its profile.')
	owner = _names.sync_file_path(profile, _names.SYNC_OWNERSHIP_FILE)
	copytree(template, target, ignore=ignore_patterns('__pycache__', '*.pyc'))
	write_json_atomic(owner, {'session_id': session['session_id']})
	session[SYNC_FIXTURE] = True


def configure_sync_environment(
	environment: dict[str, str], session: dict[str, Any],
) -> None:
	"""Only opted-in sessions get the marker and the startup null keyring."""
	environment.pop(_names.SYNC_PROFILE_ENV, None)
	environment.pop(_names.MANUAL_SYNC_PROFILE_ENV, None)
	if session.get(SYNC_FIXTURE) is True:
		environment[_names.SYNC_PROFILE_ENV] = str(_owned_profile(session))
		environment[_names.KEYRING_BACKEND_ENV] = _names.NULL_KEYRING_BACKEND


def wait_for_sync_fixture(
	session: dict[str, Any], clock: Callable[[], float], sleep: Callable[[float], None],
) -> None:
	"""Wait for the launched process to replace the previous start's state."""
	path = _state_path(session)
	previous_start = session.get(_START_ID)
	deadline = clock() + _START_TIMEOUT_S
	while True:
		try:
			state = _read_process_state(session, path)
			if state.start_id == previous_start:
				raise _StatePending('Sync fixture state is from the previous start.')
		except (_StatePending, PermissionError) as error:
			remaining = deadline - clock()
			if remaining <= 0:
				raise RuntimeError(
					f'Sync fixture did not start within {_START_TIMEOUT_S} seconds. '
					f'{error}',
				) from error
			sleep(min(_STATE_POLL_INTERVAL_S, remaining))
		else:
			session[_START_ID] = state.start_id
			return


def read_fixture_state(session: dict[str, Any]) -> 'SyncRuntimeState':
	"""Read typed evidence for the start the driver confirmed was ready."""
	try:
		return read_confirmed_state(session)
	except PermissionError as error:
		raise RuntimeError('Sync fixture state is temporarily unreadable.') from error


def read_confirmed_state(session: dict[str, Any]) -> 'SyncRuntimeState':
	"""Read the confirmed start, letting polling callers handle sharing denials."""
	state = _read_process_state(session, _state_path(session))
	if state.start_id != session.get(_START_ID):
		raise RuntimeError('Sync fixture state has no matching confirmed start.')
	return state


def _state_path(session: dict[str, Any]) -> Path:
	if session.get(SYNC_FIXTURE) is not True:
		raise RuntimeError('Sync fixture is not enabled for this session.')
	return _names.sync_file_path(_owned_profile(session), _names.SYNC_STATE_FILE)


def _read_process_state(session: dict[str, Any], path: Path) -> 'SyncRuntimeState':
	try:
		data = _names.read_json_object(path, 'state')
		if data is None:
			raise _StatePending('Sync fixture state has not been published.')
		state = _names.SyncRuntimeState.from_json(data)
	except ValueError as error:
		raise RuntimeError(f'Sync fixture state is invalid. {error}') from error
	if state.session_id != session['session_id']:
		raise RuntimeError('Sync fixture state belongs to another session.')
	if state.pid != session.get('fman_pid', session.get('pid')):
		raise _StatePending('Sync fixture state belongs to another process.')
	return state


def _owned_profile(session: dict[str, Any]) -> Path:
	session_id = session.get('session_id')
	configured = session.get('profile')
	if _names.is_sync_id(session_id) and isinstance(configured, str):
		profile = Path(configured)
		expected = driver_sessions_root() / session_id / 'profile'
		if profile == expected and profile.resolve() == expected:
			return profile
	raise RuntimeError('Sync fixture profile is outside its driver session.')


def _require_matching_session(call: '_Call') -> None:
	session_id = getattr(call.args, 'session', None)
	if not session_id or session_id != call.session.get('session_id'):
		raise RuntimeError(f'{call.args.action} requires the matching --session.')


def _state_command(call: '_Call') -> dict[str, object]:
	_require_matching_session(call)
	return asdict(read_fixture_state(call.session))


@contextmanager
def _control_command(
	call: '_Call',
) -> Iterator[tuple[Path, 'SyncControl', 'SyncRuntimeState']]:
	_require_matching_session(call)
	with locked_fixture_control(call.session, call.args.session) as path:
		state = read_fixture_state(call.session)
		yield path, _names.SyncControl.read(path, state.start_id), state


@contextmanager
def locked_fixture_control(
	session: dict[str, Any], session_id: str,
) -> Iterator[Path]:
	"""Protect control mutations for one explicitly named, opted-in session."""
	if not session_id or session_id != session.get('session_id'):
		raise RuntimeError('The sync fixture requires the matching --session.')
	if session.get(SYNC_FIXTURE) is not True:
		raise RuntimeError('Sync fixture is not enabled for this session.')
	profile = _owned_profile(session)
	with _driver_control_lock(profile):
		yield _names.sync_file_path(profile, _names.SYNC_CONTROL_FILE)


@contextmanager
def _driver_control_lock(profile: Path) -> Iterator[None]:
	# Serialize the read/modify/write and the argument-free command invocation
	# across driver calls. Neither platform needs an extra file in the profile.
	if os.name == 'nt':
		try:
			with CheckLock(f'Local\\fman-ui-sync-{profile.parent.name}'):
				yield
		except CheckStop as error:
			raise RuntimeError(_CONTROL_BUSY) from error
		return

	import fcntl

	descriptor = os.open(profile, os.O_RDONLY)
	try:
		try:
			fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except BlockingIOError as error:
			raise RuntimeError(_CONTROL_BUSY) from error
		yield
	finally:
		os.close(descriptor)


def write_fixture_control(path: Path, control: 'SyncControl') -> None:
	"""Atomically publish fixture requests, tolerating brief reader sharing."""
	for attempt in range(_CONTROL_WRITE_ATTEMPTS):
		try:
			write_json_atomic(path, asdict(control))
		except PermissionError:
			if attempt + 1 == _CONTROL_WRITE_ATTEMPTS:
				raise
			sleep(.01)
		else:
			return


def _prepare_command(call: '_Call') -> dict[str, object]:
	with _control_command(call) as (path, control, _state):
		request = _names.SyncPreparationRequest(
			uuid4().hex, _names.SyncScenario(call.args.scenario),
		)
		write_fixture_control(path, replace(control, preparation=request))
		deadline = monotonic() + _PREPARATION_TIMEOUT_S
		try:
			call.api(call.session, 'POST', '/v1/command', {
				'name': _names.PREPARE_SYNC_FIXTURE_COMMAND, 'args': {},
			})
		except TimeoutError:
			pass
		except URLError as error:
			if not isinstance(error.reason, TimeoutError):
				raise
		while True:
			try:
				result = read_confirmed_state(call.session).preparation
			except PermissionError:
				result = None
			if result is not None and result.request_id == request.request_id:
				if result.error is not None:
					raise RuntimeError(result.error)
				return asdict(result)
			remaining = deadline - monotonic()
			if remaining <= 0:
				write_fixture_control(path, replace(control, preparation=None))
				raise RuntimeError(
					f'Sync fixture preparation did not finish within '
					f'{_PREPARATION_TIMEOUT_S} seconds.',
				)
			sleep(min(_STATE_POLL_INTERVAL_S, remaining))


def _hold_command(call: '_Call') -> dict[str, object]:
	with _control_command(call) as (path, control, state):
		if state.hold is _names.SyncHoldPhase.HELD or (
			control.hold is not None and control.hold.request_id != state.hold_id
		):
			raise RuntimeError('A sync fixture hold is already armed or active.')
		hold = _names.SyncHoldRequest(uuid4().hex, _names.SyncRequest(call.args.target))
		write_fixture_control(path, replace(control, hold=hold))
		return {
			'hold_id': hold.request_id, 'hold': 'armed', 'target': hold.target.value,
		}


def _release_command(call: '_Call') -> dict[str, object]:
	with _control_command(call) as (path, control, _state):
		if control.hold is not None:
			write_fixture_control(path, replace(control, hold=None))
		return {'release_requested': control.hold is not None}


SYNC_FIXTURE_HANDLERS = {
	SYNC_FIXTURE_STATE: _state_command,
	SYNC_FIXTURE_PREPARE: _prepare_command,
	SYNC_FIXTURE_HOLD: _hold_command,
	SYNC_FIXTURE_RELEASE: _release_command,
}
