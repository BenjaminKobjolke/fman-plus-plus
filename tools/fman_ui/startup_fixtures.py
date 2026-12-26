"""Wait until requested startup folders are visible in both panes."""

import string
import time
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import unquote, urlparse

from sync_fixture import SYNC_FIXTURE, wait_for_sync_fixture


TIMEOUT_SECONDS = 30
Api = Callable[[Dict[str, Any], str, str], Dict[str, Any]]


def _normalize(value: Any) -> Optional[str]:
	if not isinstance(value, str) or not value or value == 'null://':
		return None
	if value[:7].casefold() == 'file://':
		suffix = value[7:]
		is_native_drive = (len(suffix) >= 3 and
			suffix[0] in string.ascii_letters and suffix[1:3] == ':/')
		if is_native_drive or value[:9].casefold() == 'file:////':
			value = suffix
		else:
			parsed = urlparse(value)
			if parsed.scheme == 'file':
				path = unquote(parsed.path)
				if parsed.netloc and parsed.netloc.casefold() != 'localhost':
					value = '//' + parsed.netloc + path
				elif len(path) > 2 and path[0] == '/' and path[2] == ':':
					value = path[1:]
				else:
					value = path
	return value.replace('/', '\\').rstrip('\\').casefold()


def _pane_paths(state: Any) -> List[Any]:
	panes = state.get('panes') if isinstance(state, dict) else None
	if not isinstance(panes, list):
		return []
	return [pane.get('path') if isinstance(pane, dict) else None for pane in panes]


def _requires_fixtures(session: Dict[str, Any], open_folders: bool) -> bool:
	# Onboarding and automation demos show deliberate dialogs before the panes open.
	return open_folders and not session.get('first_start') and 'demo' not in session


def wait_for_fixtures(session: Dict[str, Any], state: Dict[str, Any],
		prompts: Dict[str, Any], api: Api, open_folders: bool = True, *,
		clock: Callable[[], float] = time.monotonic,
		sleep: Callable[[float], None] = time.sleep,
		timeout: float = TIMEOUT_SECONDS) -> Dict[str, Any]:
	"""Poll state until both pane paths match the requested launch folders."""
	requires_folders = _requires_fixtures(session, open_folders)
	requires_sync = session.get(SYNC_FIXTURE) is True
	dialog = prompts.get('dialog') if isinstance(prompts, dict) else None
	if (
		(requires_folders or requires_sync) and dialog
		and 'failed to load' in str(dialog).casefold()
	):
		raise RuntimeError('fman plugin startup failed: %s' % dialog)
	if requires_sync:
		wait_for_sync_fixture(session, clock, sleep)
	if not requires_folders:
		state['startup_prompts'] = prompts
		return state
	expected = (session['left'], session['right'])
	deadline = clock() + timeout
	last = state
	while True:
		paths = _pane_paths(last)
		if len(paths) >= 2 and all(
				_normalize(actual) == _normalize(wanted)
				for actual, wanted in zip(paths[:2], expected)):
			last['startup_prompts'] = prompts
			return last
		if clock() >= deadline:
			break
		sleep(.25)
		try:
			last = api(session, 'GET', '/v1/state')
		except (OSError, RuntimeError) as error:
			raise RuntimeError(
				'fman fixture startup API failed: ' + str(error)) from error
	raise RuntimeError(
		'fman did not open requested fixture folders; expected %r, last paths %r, '
		'startup dialog %r' % (expected, paths, dialog))
