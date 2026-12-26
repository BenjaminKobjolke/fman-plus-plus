"""Answer the scripting API's HTTP requests."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler
import hmac
import json
import logging
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PyQt5.QtCore import QPoint

from fman.impl.scripting.actions import (
	InvalidPane, ScriptingActions, UnknownCommand,
)
from fman.impl.scripting.automation import (
	AutomationActions, FileListHidden, UnknownFile, UnsafeDrag,
)
from fman.impl.scripting.config import (
	AUTHORIZATION_HEADER,
	CLICK_PATH,
	CLIPBOARD_CHECK_PATH,
	COMMAND_PATH,
	COMMANDS_PATH,
	CONTEXT_MENU_CHOOSE_PATH,
	CONTEXT_MENU_PATH,
	DIALOG_PATH,
	DRAG_FILES_PATH,
	DRAG_PATH,
	DROP_PATH,
	FILES_PATH,
	HOVER_PATH,
	KEYS_PATH,
	LINKS_PATH,
	LISTING_PATH,
	NATIVE_WINDOWS_CLOSE_PATH,
	NATIVE_WINDOWS_PATH,
	ORIGIN_HEADER,
	SCREENSHOT_PATH,
	STATE_PATH,
	STATUS_PATH,
	ScriptingApiConfig,
	VIEWER_PATH,
	WHEEL_PATH,
	WINDOW_PATH,
)
from fman.impl.scripting.context_menu import ContextMenuUnavailable
from fman.impl.scripting.external_drop import (
	DROP_ACTIONS, DropRequest, DropTargetMissing,
)
from fman.impl.scripting.link_capture import LinkCapture
from fman.impl.scripting.native_readout import validate_window_position
from fman.impl.scripting.wheel_input import WheelRequest
from fman.impl.scripting.window_resize import UnknownScreen
from fman.impl.util.qt.key_events import MODIFIERS, parse_chord


_LOG = logging.getLogger(__name__)
_MAX_BODY_SIZE = 1024 * 1024
_MIN_WINDOW_DIMENSION = 200
_MAX_WINDOW_DIMENSION = 10000


def _pane_index(query):
	values = query.get('pane', ['0'])
	if len(values) != 1:
		raise ValueError()
	try:
		return int(values[0])
	except ValueError:
		raise ValueError('pane must be an integer.') from None


def _clipboard_check_query(query):
	pane = _pane_index(query)
	if pane < 0:
		raise ValueError('pane must be at least 0.')
	forward_slashes = query.get('forward_slashes', ['0'])
	if len(forward_slashes) != 1 or forward_slashes[0] not in ('0', '1'):
		raise ValueError('forward_slashes must be a single 0 or 1.')
	return pane, forward_slashes[0] == '1'


def _keys_error(payload: dict[str, object]) -> str | None:
	keys, text = payload.get('keys'), payload.get('text')
	key_down, key_up = payload.get('key_down'), payload.get('key_up')
	if all(value is None for value in (keys, text, key_down, key_up)):
		return 'Provide keys and/or text.'
	if key_down is not None and key_up is not None:
		return 'Provide key_down or key_up, not both.'
	modifier = key_down if key_down is not None else key_up
	if modifier is not None and (
		not isinstance(modifier, str) or modifier not in MODIFIERS
	):
		return 'modifier must be Shift, Ctrl, Alt or Meta.'
	error = None if keys is None else _chords_error(keys)
	if error is None and text is not None and not isinstance(text, str):
		return 'text must be a string.'
	return error


def _chords_error(keys: object) -> str | None:
	if not isinstance(keys, list) or any(not isinstance(key, str) for key in keys):
		return 'keys must be a list of strings.'
	try:
		for key in keys:
			parse_chord(key)
	except ValueError as error:
		return str(error)
	return None


@dataclass(frozen=True)
class RequestContext:
	"""What the handler of every request needs from the running server."""

	config: ScriptingApiConfig
	token: str
	actions: ScriptingActions
	automation_actions: AutomationActions | None
	link_capture: LinkCapture | None


class ScriptingRequestHandler(BaseHTTPRequestHandler):
	def __init__(self, context: RequestContext, *args) -> None:
		# The base class answers the request inside its constructor.
		self._context = context
		super().__init__(*args)

	def do_GET(self):
		if not self._authorize():
			return
		url = urlsplit(self.path)
		if url.path == STATE_PATH:
			self._send_json(200, self._context.actions.get_state())
		elif url.path == COMMANDS_PATH:
			self._send_json(
				200, self._context.actions.get_commands(self._context.config))
		elif url.path not in self._AUTOMATION_GET:
			self._send_error(404, 'Unknown path.')
		elif self._automation_enabled():
			query = parse_qs(url.query, keep_blank_values=True)
			self._AUTOMATION_GET[url.path](self, query)

	def do_POST(self):
		if not self._authorize():
			return
		body = self._read_body()
		if body is None:
			return
		path = urlsplit(self.path).path
		if path != COMMAND_PATH and path not in self._AUTOMATION_POST:
			self._send_error(404, 'Unknown path.')
			return
		try:
			payload = json.loads(body.decode('utf-8'))
		except (UnicodeDecodeError, ValueError):
			self._send_error(400, 'Request body must be valid UTF-8 JSON.')
			return
		if not isinstance(payload, dict):
			self._send_error(400, 'Request body must be a JSON object.')
			return
		if path == COMMAND_PATH:
			self._command(payload)
		elif self._automation_enabled():
			self._AUTOMATION_POST[path](self, payload)

	def _screenshot(self, query):
		if query.get('scope', ['window']) == ['screen']:
			png = self._context.automation_actions.screen_png()
		else:
			png = self._context.automation_actions.screenshot_png()
		self._send_bytes(200, 'image/png', png)

	def _native_windows(self, _query):
		self._send_json(200, self._context.automation_actions.native_windows())

	def _dialog(self, _query):
		self._send_json(200, {
			'dialog': self._context.automation_actions.get_dialog(),
		})

	def _inspect_context_menu(self, _query):
		try:
			snapshot = self._context.automation_actions.get_context_menu()
		except ContextMenuUnavailable as error:
			self._send_error(409, str(error))
		else:
			self._send_json(200, asdict(snapshot))

	def _links(self, _query):
		if self._context.link_capture is None:
			self._send_error(503, 'Link capture is unavailable.')
			return
		self._send_json(200, self._context.link_capture.snapshot())

	def _status(self, _query):
		self._send_json(200, asdict(
			self._context.automation_actions.get_status_snapshot()))

	def _files(self, query):
		self._send_pane(query, lambda pane: {
			'files': self._context.automation_actions.get_visible_files(pane)})

	def _listing(self, query):
		self._send_pane(query, lambda pane: asdict(
			self._context.automation_actions.get_listing_readout(pane)))

	def _viewer(self, query):
		self._send_pane(query, lambda pane: {
			'viewer': self._context.automation_actions.get_viewer(pane)})

	def _send_pane(
		self, query: dict[str, list[str]], read: Callable[[int], dict[str, object]],
	) -> None:
		try:
			pane = _pane_index(query)
			value = read(pane)
		except (ValueError, InvalidPane) as error:
			self._send_error(400, str(error) or 'pane must be an integer.')
		else:
			self._send_json(200, {'pane': pane, **value})

	def _clipboard_check(self, query):
		try:
			result = self._context.automation_actions.check_clipboard(
				*_clipboard_check_query(query))
		except (ValueError, InvalidPane) as error:
			self._send_error(400, str(error) or 'Invalid clipboard check query.')
		else:
			self._send_json(200, asdict(result))

	def _command(self, payload):
		name = payload.get('name')
		args = payload.get('args', {})
		pane = payload.get('pane')
		if not isinstance(name, str) or not name:
			self._send_error(400, 'name must be a non-empty string.')
			return
		if not isinstance(args, dict):
			self._send_error(400, 'args must be an object.')
			return
		if pane is not None and (
			not isinstance(pane, int) or isinstance(pane, bool)
		):
			self._send_error(400, 'pane must be an integer.')
			return
		if not self._context.config.is_command_allowed(name):
			self._send_error(403, 'Command is not allowed.')
			return
		try:
			self._context.actions.run_command(name, args, pane)
		except UnknownCommand:
			self._send_error(404, 'Unknown command.')
		except InvalidPane as error:
			self._send_error(400, str(error))
		else:
			self._send_json(200, {'ok': True})

	def _close_native_windows(self, _payload):
		self._send_json(200, {
			'closed': self._context.automation_actions.close_native_windows(),
		})

	def _window(self, payload):
		width, height = payload.get('width'), payload.get('height')
		if any(
			not isinstance(value, int) or isinstance(value, bool)
			or not _MIN_WINDOW_DIMENSION <= value <= _MAX_WINDOW_DIMENSION
			for value in (width, height)
		):
			self._send_error(
				400,
				'width and height must be integers from 200 to 10000.')
			return
		try:
			optional = validate_window_position(payload)
		except ValueError as error:
			self._send_error(400, str(error))
			return
		try:
			size = self._context.automation_actions.resize_window(
				width, height, **optional)
		except UnknownScreen as error:
			self._send_error(400, 'Only %s screen(s) available.' %
				error.screen_count)
			return
		self._send_json(200, {'ok': True, **asdict(size)})

	def _authorize(self):
		if not self._context.config.is_client_allowed(self.client_address[0]):
			self._send_error(403, 'Client address is not allowed.')
			return False
		if self.headers.get(ORIGIN_HEADER) is not None:
			self._send_error(403, 'Browser requests are not allowed.')
			return False
		authorization = self.headers.get(AUTHORIZATION_HEADER, '')
		prefix = 'Bearer '
		provided = (
			authorization[len(prefix):]
			if authorization.startswith(prefix) else '')
		if not hmac.compare_digest(provided, self._context.token):
			self._send_error(401, 'Missing or invalid bearer token.')
			return False
		return True

	def _automation_enabled(self):
		if self._context.config.automation:
			return True
		self._send_error(403, 'Automation is disabled.')
		return False

	def _choose_context_menu(self, payload: dict[str, object]) -> None:
		menu_id = payload.get('menu_id')
		action_id = payload.get('action_id')
		if (not isinstance(menu_id, str) or not menu_id.strip()
				or not isinstance(action_id, str) or not action_id.strip()):
			self._send_error(
				400, 'menu_id and action_id must be non-empty strings.')
			return
		try:
			self._context.automation_actions.choose_context_menu(menu_id, action_id)
		except ContextMenuUnavailable as error:
			self._send_error(409, str(error))
		else:
			self._send_json(200, {'ok': True})

	def _keys(self, payload):
		error = _keys_error(payload)
		if error is not None:
			self._send_error(400, error)
			return
		actions = self._context.automation_actions
		for name, act in (
			('keys', actions.send_keys), ('text', actions.type_text),
			('key_down', actions.key_down), ('key_up', actions.key_up),
		):
			value = payload.get(name)
			if value is not None:
				act(value)
		self._send_json(200, {'ok': True})

	def _click(self, payload):
		button = payload.get('button', 'left')
		double = payload.get('double', False)
		has_file = 'file' in payload
		has_coordinates = 'x' in payload or 'y' in payload
		if has_file == has_coordinates:
			self._send_error(400, 'Provide file or x and y, but not both.')
			return
		if button not in ('left', 'right', 'middle'):
			self._send_error(400, 'button must be left, right or middle.')
			return
		if not isinstance(double, bool):
			self._send_error(400, 'double must be a boolean.')
			return
		if has_file:
			self._click_file(payload, button, double)
			return
		x, y = payload.get('x'), payload.get('y')
		if any(not isinstance(value, int) or isinstance(value, bool)
			for value in (x, y)):
			self._send_error(400, 'x and y must be integers.')
			return
		self._context.automation_actions.click_at(x, y, button, double)
		self._send_json(200, {'ok': True})

	def _click_file(self, payload, button, double):
		pane = payload.get('pane', 0)
		file_url = payload.get('file')
		if not isinstance(pane, int) or isinstance(pane, bool):
			self._send_error(400, 'pane must be an integer.')
			return
		if not isinstance(file_url, str) or not file_url:
			self._send_error(400, 'file must be a non-empty string.')
			return
		try:
			self._context.automation_actions.click_file(
				pane, file_url, button, double)
		except InvalidPane as error:
			self._send_error(400, str(error))
		except FileListHidden:
			self._send_error(
				409, 'The file list is hidden behind a mounted view.')
		except UnknownFile:
			self._send_error(404, 'Unknown file.')
		else:
			self._send_json(200, {'ok': True})

	def _wheel(self, payload: dict[str, object]) -> None:
		try:
			request = WheelRequest.from_payload(payload)
			self._context.automation_actions.wheel_at(request)
		except ValueError as error:
			self._send_error(400, str(error))
			return
		self._send_json(200, {'ok': True})

	def _drag(self, payload):
		coordinates = tuple(
			payload.get(name) for name in ('x', 'y', 'to_x', 'to_y'))
		if any(not isinstance(value, int) or isinstance(value, bool)
			for value in coordinates):
			self._send_error(
				400, 'x, y, to_x and to_y must be integers.')
			return
		start = QPoint(coordinates[0], coordinates[1])
		end = QPoint(coordinates[2], coordinates[3])
		try:
			self._context.automation_actions.drag_at(start, end)
		except UnsafeDrag as error:
			self._send_error(400, str(error))
		else:
			self._send_json(200, {'ok': True})

	def _drop(self, payload):
		pane = payload.get('pane')
		files = payload.get('files')
		onto = payload.get('onto')
		action = payload.get('action', 'default')
		if not isinstance(pane, int) or isinstance(pane, bool):
			self._send_error(400, 'pane must be an integer.')
			return
		if not isinstance(files, list) or not files or any(
			not isinstance(file, str) or not Path(file).is_absolute()
				or not Path(file).is_file()
			for file in files
		):
			self._send_error(
				400,
				'files must be a non-empty list of existing absolute files.',
			)
			return
		if onto is not None and not isinstance(onto, str):
			self._send_error(400, 'onto must be a string.')
			return
		if not isinstance(action, str) or action not in DROP_ACTIONS:
			self._send_error(
				400, 'action must be copy, move or default.')
			return
		try:
			result = self._context.automation_actions.drop_files(DropRequest(
				pane, files, onto, action))
		except (InvalidPane, DropTargetMissing, ValueError) as error:
			self._send_error(400, str(error))
			return
		except FileListHidden:
			self._send_error(
				409, 'The file list is hidden behind a mounted view.')
			return
		self._send_json(200, {'ok': True, **asdict(result)})

	def _drag_files(self, payload):
		from fman.impl.scripting.pane_drag import parse_pane_drag

		try:
			request = parse_pane_drag(payload)
			result = self._context.automation_actions.drag_files(request)
		except (ValueError, InvalidPane, DropTargetMissing) as error:
			self._send_error(400, str(error))
			return
		except UnknownFile:
			self._send_error(404, 'Unknown file.')
			return
		except FileListHidden:
			self._send_error(
				409, 'The file list is hidden behind a mounted view.')
			return
		self._send_json(200, {'ok': True, **asdict(result)})

	def _hover(self, payload):
		x, y = payload.get('x'), payload.get('y')
		if any(not isinstance(value, int) or isinstance(value, bool)
			for value in (x, y)):
			self._send_error(400, 'x and y must be integers.')
			return
		result = self._context.automation_actions.hover_at(x, y)
		self._send_json(200, {'ok': True, **result})

	def _read_body(self):
		length = self.headers.get('Content-Length', '0')
		try:
			length = int(length)
		except ValueError:
			self._send_error(400, 'Content-Length must be an integer.')
			return None
		if length < 0:
			self._send_error(400, 'Content-Length must not be negative.')
			return None
		if length > _MAX_BODY_SIZE:
			self._send_error(413, 'Request body is too large.')
			return None
		return self.rfile.read(length)

	def _send_json(self, status, value):
		body = json.dumps(value).encode('utf-8')
		self._send_bytes(status, 'application/json; charset=utf-8', body)

	def _send_bytes(self, status, content_type, body):
		self.send_response(status)
		self.send_header('Content-Type', content_type)
		self.send_header('Content-Length', str(len(body)))
		self.end_headers()
		self.wfile.write(body)

	def _send_error(self, status, message):
		self._send_json(status, {'error': message})

	def log_message(self, format_, *args):
		_LOG.debug('HTTP request: ' + format_, *args)

	_AUTOMATION_GET = {
		SCREENSHOT_PATH: _screenshot,
		NATIVE_WINDOWS_PATH: _native_windows,
		DIALOG_PATH: _dialog,
		CONTEXT_MENU_PATH: _inspect_context_menu,
		LINKS_PATH: _links,
		STATUS_PATH: _status,
		FILES_PATH: _files,
		LISTING_PATH: _listing,
		VIEWER_PATH: _viewer,
		CLIPBOARD_CHECK_PATH: _clipboard_check,
	}
	_AUTOMATION_POST = {
		KEYS_PATH: _keys,
		CLICK_PATH: _click,
		WHEEL_PATH: _wheel,
		DRAG_PATH: _drag,
		DROP_PATH: _drop,
		DRAG_FILES_PATH: _drag_files,
		HOVER_PATH: _hover,
		WINDOW_PATH: _window,
		NATIVE_WINDOWS_CLOSE_PATH: _close_native_windows,
		CONTEXT_MENU_CHOOSE_PATH: _choose_context_menu,
	}
