"""Dispatch commands that operate on an active UI automation session."""

import json
import ntpath
import os
from pathlib import Path
import time
from urllib.error import URLError
from urllib.parse import urlsplit

from editor_file import run_editor_file
from guards import fence_roots, guard_drop_sources, guard_input, is_inside
from fixtures import (
	MAPPED_DRIVE_APP_NAME, MAPPED_DRIVE_CONTENT, MAPPED_DRIVE_FILE,
	MAPPED_DRIVE_RECEIPT,
)
from session_reaper import SESSION_FILE
from session_select import CURRENT_FILE, refresh_current
from window_size import capture_screenshot, png_size


def dispatch(args, session, api, settle):
	profile = session.get('profile')
	if profile is not None:
		session_file = Path(profile).parent / SESSION_FILE
		if session_file.exists():
			os.utime(session_file, None)
	unfenced = args.action in (
		'window', 'native-windows', 'close-native-windows',
	)
	state = None if unfenced else guard_input(session, args, api)
	if args.action == 'read-check':
		return _read_check(session, state, api)
	if args.action == 'editor-file':
		return run_editor_file(args, session, settle)
	if args.action in ('state', 'commands'):
		return api(session, 'GET', '/v1/' + args.action)
	if args.action == 'files':
		return api(session, 'GET', '/v1/files?pane=%d' % args.pane)
	if args.action == 'dialog':
		return api(session, 'GET', '/v1/dialog')
	if args.action == 'links':
		return api(session, 'GET', '/v1/links')
	if args.action == 'native-windows':
		return api(session, 'GET', '/v1/native-windows')
	if args.action == 'close-native-windows':
		return api(session, 'POST', '/v1/native-windows/close', {})
	if args.action == 'viewer':
		return api(session, 'GET', '/v1/viewer?pane=%d' % args.pane)
	if args.action == 'command':
		payload = {
			'name': args.name, 'args': json.loads(args.args_json),
			'pane': args.pane,
		}
		try:
			result = api(session, 'POST', '/v1/command', payload)
		except (TimeoutError, URLError) as error:
			if isinstance(error, URLError) and not isinstance(
					error.reason, TimeoutError):
				raise
			try:
				dialog = api(session, 'GET', '/v1/dialog').get('dialog')
			except (OSError, RuntimeError, URLError):
				raise error
			if dialog is None:
				raise error
			return {'running': True, 'dialog': dialog}
		settle(args.settle)
		return result
	if args.action == 'keys':
		result = api(session, 'POST', '/v1/keys', {'keys': args.chords})
		settle(args.settle)
		return result
	if args.action in ('key-down', 'key-up'):
		operation = 'key_down' if args.action == 'key-down' else 'key_up'
		result = api(session, 'POST', '/v1/keys', {operation: args.modifier})
		settle(args.settle)
		return result
	if args.action == 'type':
		result = api(session, 'POST', '/v1/keys', {'text': args.text})
		settle(args.settle)
		return result
	if args.action == 'click':
		if args.file is not None:
			pane_index, file_url = _resolve_file_url(
				state, args.pane, args.file)
			payload = {'pane': pane_index, 'file': file_url}
		else:
			if args.y is None:
				raise RuntimeError('Both --x and --y are required.')
			payload = {'x': args.x, 'y': args.y}
		payload.update({
			'button': 'right' if args.right
				else 'middle' if getattr(args, 'middle', False) else 'left',
			'double': args.double,
		})
		result = api(session, 'POST', '/v1/click', payload)
		settle(args.settle)
		return result
	if args.action == 'drag':
		payload = {
			'x': args.x, 'y': args.y, 'to_x': args.to_x, 'to_y': args.to_y,
		}
		result = api(session, 'POST', '/v1/drag', payload)
		settle(args.settle)
		return result
	if args.action == 'drop':
		action = 'default'
		if args.copy:
			action = 'copy'
		elif args.move:
			action = 'move'
		payload = {
			'pane': args.pane,
			'files': guard_drop_sources(session, args.file),
			'onto': args.onto,
			'action': action,
		}
		result = api(session, 'POST', '/v1/drop', payload)
		settle(args.settle)
		return result
	if args.action == 'drag-file':
		source_pane = args.pane
		_pane_path(state, args.to_pane)
		files = [
			_resolve_file_url(state, source_pane, file_name)[1]
			for file_name in args.file
		]
		onto = None
		if args.onto is not None:
			onto = _resolve_file_url(state, args.to_pane, args.onto)[1]
		action = 'default'
		if args.copy:
			action = 'copy'
		elif args.move:
			action = 'move'
		result = api(session, 'POST', '/v1/drag-files', {
			'source_pane': source_pane,
			'files': files,
			'pane': args.to_pane,
			'onto': onto,
			'action': action,
		})
		settle(args.settle)
		return result
	if args.action == 'hover':
		result = api(session, 'POST', '/v1/hover', {
			'x': args.x, 'y': args.y,
		})
		settle(args.settle)
		return result
	if args.action == 'window':
		screen = getattr(args, 'screen', None)
		x = getattr(args, 'x', None)
		y = getattr(args, 'y', None)
		if screen is not None and (x is not None or y is not None):
			raise RuntimeError('--screen cannot be combined with --x or --y.')
		payload = {'width': args.width, 'height': args.height}
		payload.update({key: value for key, value in (
			('x', x), ('y', y), ('screen', screen),
		) if value is not None})
		result = api(session, 'POST', '/v1/window', payload)
		session['requested_window'] = {
			'width': args.width, 'height': args.height,
		}
		session['window'] = result
		session_file = Path(session['profile']).parent / SESSION_FILE
		session_data = json.dumps(session, indent=2)
		session_file.write_text(session_data, encoding='utf-8')
		current_file = session_file.parent.parent / CURRENT_FILE
		refresh_current(current_file, session)
		return result
	if args.action == 'screenshot':
		data = capture_screenshot(
			session, api, screen=getattr(args, 'screen', None))
		Path(args.png_path).parent.mkdir(parents=True, exist_ok=True)
		Path(args.png_path).write_bytes(data)
		width, height = png_size(data)
		return {
			'path': str(Path(args.png_path).resolve()),
			'width': width, 'height': height,
		}
	raise RuntimeError('Unknown command.')


def _read_check(session, state, api):
	file_path = session.get('mapped_drive_file')
	if not isinstance(file_path, str):
		raise RuntimeError('Launch with --mapped-drive before running read-check.')
	file_url = Path(file_path).as_uri()
	if not is_inside(file_url, fence_roots(session)):
		raise RuntimeError('Mapped fixture file is outside the session fixture.')
	if not state['panes'] or not is_inside(
			state['panes'][0].get('path'), [session.get('mapped_drive_root')]):
		raise RuntimeError('The left pane must remain in the mapped fixture folder.')
	root = Path(session['profile']).parent.resolve()
	receipt_path = root / MAPPED_DRIVE_RECEIPT
	if receipt_path.parent != root:
		raise RuntimeError('The test app receipt must stay inside the session.')
	receipt_path.unlink(missing_ok=True)
	api(session, 'POST', '/v1/click', {
		'pane': 0, 'file': file_url, 'button': 'left', 'double': False,
	})
	api(session, 'POST', '/v1/command', {
		'name': 'OpenWith', 'args': {'app': MAPPED_DRIVE_APP_NAME}, 'pane': 0,
	})
	deadline = time.monotonic() + 8
	while time.monotonic() < deadline:
		if receipt_path.is_file():
			try:
				receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
			except (OSError, ValueError):
				receipt = None
			if isinstance(receipt, dict) and \
					isinstance(receipt.get('path'), str) and \
					receipt.get('file') == MAPPED_DRIVE_FILE and \
					receipt.get('content') == MAPPED_DRIVE_CONTENT and \
					ntpath.normcase(receipt.get('path', '')) == \
					ntpath.normcase(ntpath.abspath(file_path)):
				return {'ok': True, 'file': receipt['file'],
					'content': receipt['content']}
		time.sleep(.1)
	raise RuntimeError('The Open with test app did not confirm the mapped fixture.')


def _resolve_file_url(state, pane_index, file_name):
	base = _pane_path(state, pane_index).rstrip('/') + '/'
	if not urlsplit(file_name).scheme:
		file_name = base + file_name
	return pane_index, file_name


def _pane_path(state, pane_index):
	if pane_index < 0 or pane_index >= len(state['panes']):
		raise RuntimeError('Pane index is out of range.')
	return state['panes'][pane_index]['path']
