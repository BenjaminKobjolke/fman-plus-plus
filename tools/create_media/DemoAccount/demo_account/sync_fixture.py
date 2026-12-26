"""Disposable server state and the one request a manual-sync still can hold."""

from collections.abc import Callable
from copy import deepcopy
from enum import Enum
from threading import Event, Lock
from urllib.parse import unquote

from .fake_api import respond as default_response


_SETTINGS_PREFIX = '/api/v1/settings/'
_PLUGIN_LIST = '/api/v1/plugin-list'
_GATE_TIMEOUT_S = 15
_UNAVAILABLE = 503


class SyncRequest(Enum):
	SETTINGS = 'settings'
	PLUGINS = 'plugins'


class RequestGate:
	"""Wait in the command worker while Qt renders the start message."""

	def __init__(self, timeout_s: float) -> None:
		self._timeout_s = timeout_s
		self._entered = Event()
		self._released = Event()
		self._expired = Event()

	@property
	def entered(self) -> bool:
		return self._entered.is_set()

	@property
	def held(self) -> bool:
		return self.entered and not self.resolved

	@property
	def resolved(self) -> bool:
		return self._released.is_set() or self._expired.is_set()

	def wait_until_entered(self, timeout_s: float) -> bool:
		return self._entered.wait(timeout_s)

	def release(self) -> None:
		self._released.set()

	def wait_for_release(self) -> bool:
		self._entered.set()
		if self._released.wait(self._timeout_s):
			return True
		self._expired.set()
		return False


class SyncFixture:
	"""Share fake sync documents across clients for a single recording."""

	def __init__(self, on_close: Callable[[], None] | None = None) -> None:
		self._on_close = on_close
		self._lock = Lock()
		self._closed = False
		self._pending: SyncRequest | None = None
		self._gate: RequestGate | None = None
		self._settings: dict[str, dict[str, object]] = {}
		self._plugins: dict[str, dict[str, object]] = {}

	def arm(
		self, request: str | SyncRequest, timeout_s: float = _GATE_TIMEOUT_S,
	) -> RequestGate:
		with self._lock:
			if self._closed or (self._gate is not None and not self._gate.resolved):
				raise RuntimeError('Cannot arm a closed or busy manual sync fixture')
			self._pending = SyncRequest(request)
			self._gate = RequestGate(timeout_s)
			return self._gate

	def close(self) -> None:
		with self._lock:
			if self._closed:
				return
			self._closed = True
			self._pending = None
			if self._gate is not None:
				self._gate.release()
		if self._on_close is not None:
			self._on_close()

	def respond(
		self, method: str, path: str, body: object,
	) -> tuple[int, dict[str, object]] | None:
		if path.startswith(_SETTINGS_PREFIX) and len(path.split('/')) == 6:
			request = SyncRequest.SETTINGS
		elif path == _PLUGIN_LIST or path.startswith(_PLUGIN_LIST + '/'):
			request = SyncRequest.PLUGINS
		else:
			return None

		can_gate = method == 'get' and (
			request is SyncRequest.SETTINGS or path == _PLUGIN_LIST
		)
		with self._lock:
			gate = None
			if can_gate and self._pending is request:
				self._pending = None
				gate = self._gate
		if gate is not None and not gate.wait_for_release():
			return _UNAVAILABLE, {}
		with self._lock:
			if self._closed:
				return _UNAVAILABLE, {}
			if request is SyncRequest.SETTINGS:
				return self._respond_settings(method, path, body)
			return self._respond_plugins(method, path, body)

	def _respond_settings(
		self, method: str, path: str, body: object,
	) -> tuple[int, dict[str, object]]:
		current = self._settings.get(path)
		if method == 'get':
			return (404, {}) if current is None else (200, deepcopy(current))
		status, document = default_response(method, path, body)
		if status != 200 or not isinstance(body, dict):
			return status, document
		revision = None if current is None else current['revision']
		if body.get('base_revision') != revision:
			return 409, {'current': deepcopy(current)}
		if current is not None:
			document['revision'] = int(current['revision']) + 1
		self._settings[path] = deepcopy(document)
		return 200, deepcopy(document)

	def _respond_plugins(
		self, method: str, path: str, body: object,
	) -> tuple[int, dict[str, object]]:
		if method == 'get' and path == _PLUGIN_LIST:
			return 200, {'plugins': deepcopy(list(self._plugins.values()))}
		name = unquote(path[len(_PLUGIN_LIST) + 1:])
		if not name:
			return _UNAVAILABLE, {}
		if method == 'put' and isinstance(body, dict) and body.get('name') == name:
			self._plugins[name] = deepcopy(body)
			return 200, deepcopy(body)
		if method == 'delete':
			self._plugins.pop(name, None)
			return 204, {}
		return _UNAVAILABLE, {}
