"""Dispatch commands that operate on an active UI automation session."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
from urllib.error import URLError

from editor_file import run_editor_file
from atomic_files import write_json_atomic
from context_menu_args import (
	CHOOSE_MENU, CONTEXT_MENU_CHOOSE_PATH, CONTEXT_MENU_PATH, INSPECT_MENU,
)
from document_fixture_models import DocumentOpenReceiptsJson
from document_open_receipts import read_document_open_receipts
from file_contents import pane_path, resolve_file_url, run_file_contents
from frame_burst import run_frames
from guards import guard_drop_sources, guard_input
from paced_typing import run_paced_typing
from paced_typing_args import ACTION as PACED_TYPING, PacedTypingOptions
from read_check import run_read_check
from session_reaper import SESSION_FILE
from session_reaper import fman_process_identity
from session_select import CURRENT_FILE, refresh_current
from status_check import run_status_check
from listing_check import run_listing_check
from window_size import capture_screenshot, png_size
from plugin_update_fixtures import advance_plugin_update_release
from command_error_fixture import command_error_reports
from sync_fixture import SYNC_FIXTURE_HANDLERS
from sync_result_check import run_sync_result_check
from sync_result_check_args import SYNC_RESULT_CHECK, SyncResultOptions
from terminal_window_check import observe_terminal_windows
from wheel_args import ACTION as WHEEL, WHEEL_PATH


@dataclass(frozen=True)
class _Call:
	"""One driver command and the session it runs against."""
	args: object
	session: dict
	api: object
	settle: object
	state: dict | None

	def get(self, path):
		return self.api(self.session, 'GET', path)

	def post_and_settle(self, path, payload):
		result = self.api(self.session, 'POST', path, payload)
		self.settle(self.args.settle)
		return result


def dispatch(args, session, api, settle):
	profile = session.get('profile')
	if profile is not None:
		session_file = Path(profile).parent / SESSION_FILE
		if session_file.exists():
			os.utime(session_file, None)
	unfenced = args.action in (
		'window', 'native-windows', 'close-native-windows',
		'status', 'status-check', 'command-error-reports', SYNC_RESULT_CHECK,
	)
	state = None if unfenced else guard_input(session, args, api)
	handler = _HANDLERS.get(args.action)
	if handler is None:
		raise RuntimeError('Unknown command.')
	return handler(_Call(args, session, api, settle, state))


def dispatch_document_open_receipts(
	sessions_root: Path, session_id: str,
) -> DocumentOpenReceiptsJson:
	return read_document_open_receipts(sessions_root, session_id).to_dict()


def _terminal_window_check(call):
	args, session = call.args, call.session
	if args.interval > args.duration:
		raise RuntimeError('--interval must not exceed --duration.')
	pid = session.get('fman_pid')
	created = session.get('fman_start_time')
	if not isinstance(pid, int) or created is None:
		raise RuntimeError('Session has no verified fman process identity.')
	window = session.get('window') or {}
	hwnd = window.get('hwnd')
	if not isinstance(hwnd, int) or isinstance(hwnd, bool) or hwnd <= 0:
		raise RuntimeError('Session has no visible fman window identity.')
	result = observe_terminal_windows(
		lambda: call.api(session, 'POST', '/v1/keys', {'keys': [args.key]}),
		target_pid=pid, target_created=created,
		target_identity=lambda: fman_process_identity(
			session.get('pid'), session.get('frozen_executable'), created),
		duration_ms=args.duration,
		interval_ms=args.interval, visible_fman_hwnd=hwnd,
		session_id=session.get('session_id', ''), key=args.key)
	return result.to_dict()


def _command(call):
	args = call.args
	payload = {
		'name': args.name, 'args': json.loads(args.args_json),
		'pane': args.pane,
	}
	try:
		result = call.api(call.session, 'POST', '/v1/command', payload)
	except (TimeoutError, URLError) as error:
		return _running_command(call, error)
	call.settle(args.settle)
	return result


def _running_command(call, error):
	if isinstance(error, URLError) and not isinstance(
			error.reason, TimeoutError):
		raise error
	try:
		dialog = call.get('/v1/dialog').get('dialog')
	except (OSError, RuntimeError, URLError):
		raise error
	if dialog is None:
		raise error
	return {'running': True, 'dialog': dialog}


def _click(call):
	args = call.args
	if args.file is not None:
		pane_index, file_url = resolve_file_url(
			call.state, args.pane, args.file)
		payload = {'pane': pane_index, 'file': file_url}
	elif args.y is None:
		raise RuntimeError('Both --x and --y are required.')
	else:
		payload = {'x': args.x, 'y': args.y}
	payload.update({
		'button': 'right' if args.right
			else 'middle' if getattr(args, 'middle', False) else 'left',
		'double': args.double,
	})
	return call.post_and_settle('/v1/click', payload)


def _drag(call):
	args = call.args
	return call.post_and_settle('/v1/drag', {
		'x': args.x, 'y': args.y, 'to_x': args.to_x, 'to_y': args.to_y,
	})


def _drop_action(args):
	if args.copy:
		return 'copy'
	if args.move:
		return 'move'
	return 'default'


def _drop(call):
	args = call.args
	return call.post_and_settle('/v1/drop', {
		'pane': args.pane,
		'files': guard_drop_sources(call.session, args.file),
		'onto': args.onto,
		'action': _drop_action(args),
	})


def _drag_file(call):
	args, state = call.args, call.state
	source_pane = args.pane
	pane_path(state, args.to_pane)
	files = [
		resolve_file_url(state, source_pane, file_name)[1]
		for file_name in args.file
	]
	onto = None
	if args.onto is not None:
		onto = resolve_file_url(state, args.to_pane, args.onto)[1]
	return call.post_and_settle('/v1/drag-files', {
		'source_pane': source_pane,
		'files': files,
		'pane': args.to_pane,
		'onto': onto,
		'action': _drop_action(args),
	})


def _window(call):
	args, session = call.args, call.session
	screen = getattr(args, 'screen', None)
	x = getattr(args, 'x', None)
	y = getattr(args, 'y', None)
	if screen is not None and (x is not None or y is not None):
		raise RuntimeError('--screen cannot be combined with --x or --y.')
	payload = {'width': args.width, 'height': args.height}
	payload.update({key: value for key, value in (
		('x', x), ('y', y), ('screen', screen),
	) if value is not None})
	result = call.api(session, 'POST', '/v1/window', payload)
	session['requested_window'] = {
		'width': args.width, 'height': args.height,
	}
	session['window'] = result
	session_file = Path(session['profile']).parent / SESSION_FILE
	write_json_atomic(session_file, session)
	current_file = session_file.parent.parent / CURRENT_FILE
	refresh_current(current_file, session)
	return result


def _screenshot(call):
	args = call.args
	data = capture_screenshot(
		call.session, call.api, screen=getattr(args, 'screen', None))
	Path(args.png_path).parent.mkdir(parents=True, exist_ok=True)
	Path(args.png_path).write_bytes(data)
	width, height = png_size(data)
	return {
		'path': str(Path(args.png_path).resolve()),
		'width': width, 'height': height,
	}


def _plugin_update_release(call):
	session = call.session
	if not session.get('plugin_update_fixtures'):
		raise RuntimeError(
			'plugin-update-release requires an update-fixture session.')
	if not session.get('plugin_update_fixture_manifest'):
		raise RuntimeError('The fixture session has no manifest path.')
	result = advance_plugin_update_release(
		Path(session['profile']),
		Path(session['plugin_update_fixture_manifest']), call.args.version)
	return {'ok': True, 'session_id': session['session_id'], **result}


_HANDLERS = {
	'read-check': lambda call: run_read_check(
		call.session, call.state, call.api),
	'editor-file': lambda call: run_editor_file(
		call.args, call.session, call.api),
	'file-contents': lambda call: run_file_contents(
		call.args, call.session, lambda: call.get('/v1/state')),
	'state': lambda call: call.get('/v1/state'),
	'commands': lambda call: call.get('/v1/commands'),
	'files': lambda call: call.get('/v1/files?pane=%d' % call.args.pane),
	'listing-check': lambda call: run_listing_check(
		pane=call.args.pane, expected_path=call.args.path,
		expected_count=call.args.count, wait_ms=call.args.wait,
		api=call.api, session=call.session).to_dict(),
	'dialog': lambda call: call.get('/v1/dialog'),
	INSPECT_MENU: lambda call: call.get(CONTEXT_MENU_PATH),
	CHOOSE_MENU: lambda call: call.api(
		call.session, 'POST', CONTEXT_MENU_CHOOSE_PATH,
		{'menu_id': call.args.menu_id, 'action_id': call.args.action_id}),
	'links': lambda call: call.get('/v1/links'),
	'status': lambda call: call.get('/v1/status'),
	'status-check': lambda call: run_status_check(
		call.args, call.session, call.api).to_dict(),
	'native-windows': lambda call: call.get('/v1/native-windows'),
	'close-native-windows': lambda call: call.api(
		call.session, 'POST', '/v1/native-windows/close', {}),
	'viewer': lambda call: call.get('/v1/viewer?pane=%d' % call.args.pane),
	'clipboard-check': lambda call: call.get(
		'/v1/clipboard-check?pane=%d&forward_slashes=%d' % (
			call.args.pane, int(call.args.forward_slashes))),
	'command': _command,
	'keys': lambda call: call.post_and_settle(
		'/v1/keys', {'keys': call.args.chords}),
	'terminal-window-check': _terminal_window_check,
	'frames': lambda call: run_frames(
		call.args, call.session, call.api),
	'key-down': lambda call: call.post_and_settle(
		'/v1/keys', {'key_down': call.args.modifier}),
	'key-up': lambda call: call.post_and_settle(
		'/v1/keys', {'key_up': call.args.modifier}),
	'type': lambda call: call.post_and_settle(
		'/v1/keys', {'text': call.args.text}),
	PACED_TYPING: lambda call: run_paced_typing(
		PacedTypingOptions.from_args(call.args), call.session, call.api).to_dict(),
	'click': _click,
	WHEEL: lambda call: call.post_and_settle(
		WHEEL_PATH, {'x': call.args.x, 'y': call.args.y, 'steps': call.args.steps}),
	'drag': _drag,
	'drop': _drop,
	'drag-file': _drag_file,
	'hover': lambda call: call.post_and_settle(
		'/v1/hover', {'x': call.args.x, 'y': call.args.y}),
	'window': _window,
	'screenshot': _screenshot,
	'plugin-update-release': _plugin_update_release,
	'command-error-reports': lambda call: command_error_reports(call.session),
	**SYNC_FIXTURE_HANDLERS,
	SYNC_RESULT_CHECK: lambda call: run_sync_result_check(
		SyncResultOptions.from_args(call.args), call.session, call.api).to_dict(),
}
