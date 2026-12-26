"""Serve the authenticated local HTTP interface for scripting fman."""

from dataclasses import asdict
from http.server import BaseHTTPRequestHandler
import hmac
import json
import logging
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from PyQt5.QtCore import QPoint

from fman.impl.scripting.config import (
	AUTHORIZATION_HEADER,
	CLIPBOARD_CHECK_PATH,
	COMMAND_PATH,
	COMMANDS_PATH,
	CLICK_PATH,
	DRAG_PATH,
	DRAG_FILES_PATH,
	DROP_PATH,
	DIALOG_PATH,
	FILES_PATH,
	LISTING_PATH,
	HOVER_PATH,
	LINKS_PATH,
	NATIVE_WINDOWS_PATH,
	NATIVE_WINDOWS_CLOSE_PATH,
	KEYS_PATH,
	ORIGIN_HEADER,
	SCREENSHOT_PATH,
	STATUS_PATH,
	STATE_PATH,
	VIEWER_PATH,
	WHEEL_PATH,
	WINDOW_PATH,
)
from fman.impl.scripting.actions import InvalidPane, UnknownCommand
from fman.impl.scripting.automation import (
	FileListHidden, UnknownFile, UnknownScreen, UnsafeDrag,
)
from fman.impl.scripting.external_drop import (
	DROP_ACTIONS, DropRequest, DropTargetMissing,
)
from fman.impl.scripting.native_readout import validate_window_position
from fman.impl.scripting.wheel_input import WheelRequest
from fman.impl.util.qt.key_events import MODIFIERS, parse_chord
from fman.impl.util.draining_http_server import DrainingHTTPServer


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


class ScriptingServer:
	def __init__(
		self, config, token, actions, automation_actions=None, link_capture=None,
	):
		self._config = config
		self._token = token
		self._actions = actions
		self._automation_actions = automation_actions
		self._link_capture = link_capture
		self._server = _ThreadingHTTPServer(
			(config.bind_address, config.port), self._make_handler()
		)
		self._server.daemon_threads = True
		self._thread = None
		self._link_capture_installed = False

	@property
	def port(self):
		return self._server.server_address[1]

	def start(self):
		if self._thread is not None:
			return
		if self._link_capture is not None and self._config.automation:
			self._link_capture.install()
			self._link_capture_installed = True
		self._thread = Thread(target=self._server.serve_forever, daemon=True)
		self._thread.start()

	def stop(self):
		if self._thread is not None:
			self._server.shutdown()
		self._server.server_close()
		self._thread = None
		if self._link_capture_installed:
			self._link_capture.uninstall()
			self._link_capture_installed = False

	def _make_handler(self):
		server = self

		class Handler(BaseHTTPRequestHandler):
			def do_GET(self):
				if not self._authorize():
					return
				path = urlsplit(self.path)
				if path.path == STATE_PATH:
					self._send_json(200, server._actions.get_state())
				elif path.path == COMMANDS_PATH:
					self._send_json(200, server._actions.get_commands(server._config))
				elif path.path == SCREENSHOT_PATH:
					if not self._automation_enabled():
						return
					query = parse_qs(path.query, keep_blank_values=True)
					if query.get('scope', ['window']) == ['screen']:
						png = server._automation_actions.screen_png()
					else:
						png = server._automation_actions.screenshot_png()
					self._send_bytes(
						200, 'image/png', png,
					)
				elif path.path == NATIVE_WINDOWS_PATH:
					if not self._automation_enabled():
						return
					self._send_json(200, server._automation_actions.native_windows())
				elif path.path == DIALOG_PATH:
					if not self._automation_enabled():
						return
					self._send_json(200, {
						'dialog': server._automation_actions.get_dialog(),
					})
				elif path.path == LINKS_PATH:
					if not self._automation_enabled():
						return
					if server._link_capture is None:
						self._send_error(503, 'Link capture is unavailable.')
						return
					self._send_json(200, server._link_capture.snapshot())
				elif path.path == STATUS_PATH:
					if not self._automation_enabled():
						return
					self._send_json(200, asdict(
						server._automation_actions.get_status_snapshot()))
				elif path.path == FILES_PATH:
					if not self._automation_enabled():
						return
					query = parse_qs(path.query, keep_blank_values=True)
					try:
						pane = _pane_index(query)
						files = server._automation_actions.get_visible_files(pane)
					except (ValueError, InvalidPane) as error:
						self._send_error(400, str(error) or 'pane must be an integer.')
					else:
						self._send_json(200, {'pane': pane, 'files': files})
				elif path.path == LISTING_PATH:
					if not self._automation_enabled():
						return
					query = parse_qs(path.query, keep_blank_values=True)
					try:
						pane = _pane_index(query)
						readout = server._automation_actions.get_listing_readout(pane)
					except (ValueError, InvalidPane) as error:
						self._send_error(400, str(error) or 'pane must be an integer.')
					else:
						self._send_json(200, {'pane': pane, **asdict(readout)})
				elif path.path == VIEWER_PATH:
					if not self._automation_enabled():
						return
					query = parse_qs(path.query, keep_blank_values=True)
					try:
						pane = _pane_index(query)
						viewer = server._automation_actions.get_viewer(pane)
					except (ValueError, InvalidPane) as error:
						self._send_error(400, str(error) or 'pane must be an integer.')
					else:
						self._send_json(200, {'pane': pane, 'viewer': viewer})
				elif path.path == CLIPBOARD_CHECK_PATH:
					if not self._automation_enabled():
						return
					query = parse_qs(path.query, keep_blank_values=True)
					try:
						result = server._automation_actions.check_clipboard(
							*_clipboard_check_query(query))
					except (ValueError, InvalidPane) as error:
						message = str(error) or 'Invalid clipboard check query.'
						self._send_error(400, message)
					else:
						self._send_json(200, asdict(result))
				else:
					self._send_error(404, 'Unknown path.')

			def do_POST(self):
				if not self._authorize():
					return
				body = self._read_body()
				if body is None:
					return
				if urlsplit(self.path).path not in (
					COMMAND_PATH, KEYS_PATH, CLICK_PATH, WHEEL_PATH, DRAG_PATH,
					DROP_PATH, DRAG_FILES_PATH, HOVER_PATH, WINDOW_PATH,
					NATIVE_WINDOWS_CLOSE_PATH,
				):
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
				path = urlsplit(self.path).path
				if path == NATIVE_WINDOWS_CLOSE_PATH:
					if not self._automation_enabled():
						return
					self._send_json(200, {
						'closed': server._automation_actions.close_native_windows(),
					})
					return
				if path == WINDOW_PATH:
					if not self._automation_enabled():
						return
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
						size = server._automation_actions.resize_window(
							width, height, **optional)
					except UnknownScreen as error:
						self._send_error(400, 'Only %s screen(s) available.' %
							error.screen_count)
						return
					self._send_json(200, {'ok': True, **asdict(size)})
					return
				if path in (KEYS_PATH, CLICK_PATH, WHEEL_PATH, DRAG_PATH, DROP_PATH,
						DRAG_FILES_PATH,
						HOVER_PATH):
					if not self._automation_enabled():
						return
					if path == KEYS_PATH:
						self._keys(payload)
					elif path == CLICK_PATH:
						self._click(payload)
					elif path == WHEEL_PATH:
						self._wheel(payload)
					elif path == HOVER_PATH:
						self._hover(payload)
					elif path == DROP_PATH:
						self._drop(payload)
					elif path == DRAG_FILES_PATH:
						self._drag_files(payload)
					else:
						self._drag(payload)
					return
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
				if not server._config.is_command_allowed(name):
					self._send_error(403, 'Command is not allowed.')
					return
				try:
					server._actions.run_command(name, args, pane)
				except UnknownCommand:
					self._send_error(404, 'Unknown command.')
				except InvalidPane as error:
					self._send_error(400, str(error))
				else:
					self._send_json(200, {'ok': True})

			def _authorize(self):
				if not server._config.is_client_allowed(self.client_address[0]):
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
				if not hmac.compare_digest(provided, server._token):
					self._send_error(401, 'Missing or invalid bearer token.')
					return False
				return True

			def _automation_enabled(self):
				if server._config.automation:
					return True
				self._send_error(403, 'Automation is disabled.')
				return False

			def _keys(self, payload):
				keys = payload.get('keys')
				text = payload.get('text')
				key_down = payload.get('key_down')
				key_up = payload.get('key_up')
				if (keys is None and text is None and key_down is None
						and key_up is None):
					self._send_error(400, 'Provide keys and/or text.')
					return
				if key_down is not None and key_up is not None:
					self._send_error(400, 'Provide key_down or key_up, not both.')
					return
				modifier = key_down if key_down is not None else key_up
				if modifier is not None and (
					not isinstance(modifier, str) or modifier not in MODIFIERS
				):
					self._send_error(400, 'modifier must be Shift, Ctrl, Alt or Meta.')
					return
				if keys is not None:
					if not isinstance(keys, list) or any(
						not isinstance(key, str) for key in keys
					):
						self._send_error(400, 'keys must be a list of strings.')
						return
					try:
						for key in keys:
							parse_chord(key)
					except ValueError as error:
						self._send_error(400, str(error))
						return
				if text is not None and not isinstance(text, str):
					self._send_error(400, 'text must be a string.')
					return
				if keys is not None:
					server._automation_actions.send_keys(keys)
				if text is not None:
					server._automation_actions.type_text(text)
				if key_down is not None:
					server._automation_actions.key_down(key_down)
				if key_up is not None:
					server._automation_actions.key_up(key_up)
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
					pane = payload.get('pane', 0)
					file_url = payload.get('file')
					if not isinstance(pane, int) or isinstance(pane, bool):
						self._send_error(400, 'pane must be an integer.')
						return
					if not isinstance(file_url, str) or not file_url:
						self._send_error(400, 'file must be a non-empty string.')
						return
					try:
						server._automation_actions.click_file(
							pane, file_url, button, double)
					except InvalidPane as error:
						self._send_error(400, str(error))
						return
					except FileListHidden:
						self._send_error(
							409, 'The file list is hidden behind a mounted view.')
						return
					except UnknownFile:
						self._send_error(404, 'Unknown file.')
						return
				else:
					x, y = payload.get('x'), payload.get('y')
					if any(not isinstance(value, int) or isinstance(value, bool)
						for value in (x, y)):
						self._send_error(400, 'x and y must be integers.')
						return
					server._automation_actions.click_at(x, y, button, double)
				self._send_json(200, {'ok': True})

			def _wheel(self, payload: dict[str, object]) -> None:
				try:
					request = WheelRequest.from_payload(payload)
					server._automation_actions.wheel_at(request)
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
					server._automation_actions.drag_at(start, end)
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
					result = server._automation_actions.drop_files(DropRequest(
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
					result = server._automation_actions.drag_files(request)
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
				result = server._automation_actions.hover_at(x, y)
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

		return Handler


class _ThreadingHTTPServer(DrainingHTTPServer):
	allow_reuse_address = True
