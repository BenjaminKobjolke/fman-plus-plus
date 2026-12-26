"""Disposable server state and the one request a manual-sync still can hold."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from threading import Event, Lock
from urllib.parse import unquote

from .driver_sync_names import PLUGIN_LIST_PATH, SyncRequest as SyncRequest
from .driver_sync_store import SyncDocuments, SyncDocumentStore
from .fake_api import respond as default_response


_GATE_TIMEOUT_S = 15
_UNAVAILABLE = 503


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
	"""Share fake sync documents across clients in one disposable profile.

	The optional hold provider returns False when a sync read should fail.
	"""

	def __init__(
		self, on_close: Callable[[], None] | None = None, *,
		document_store: SyncDocumentStore | None = None,
		hold_provider: Callable[[SyncRequest], bool] | None = None,
	) -> None:
		self._on_close = on_close
		self._lock = Lock()
		self._closed = False
		self._pending: SyncRequest | None = None
		self._gate: RequestGate | None = None
		self._document_store = document_store
		self._documents = (
			SyncDocuments() if document_store is None else document_store.load()
		)
		self._hold_provider = hold_provider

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

	def update_documents(
		self, update: Callable[[SyncDocuments], SyncDocuments],
	) -> SyncDocuments:
		"""Publish a prepared snapshot without routing its reads through a hold."""
		with self._lock:
			if self._closed:
				raise RuntimeError('Cannot prepare a closed sync fixture')
			documents = update(deepcopy(self._documents))
			self._save_documents(documents)
			return deepcopy(documents)

	def respond(
		self, method: str, path: str, body: object,
	) -> tuple[int, dict[str, object]] | None:
		request = SyncRequest.for_path(path)
		if request is None:
			return None

		can_gate = method == 'get' and (
			request is SyncRequest.SETTINGS or path == PLUGIN_LIST_PATH
		)
		with self._lock:
			if self._closed:
				return _UNAVAILABLE, {}
			gate = None
			if can_gate and self._pending is request:
				self._pending = None
				gate = self._gate
		# A hold runs outside the lock so other requests and close can proceed.
		if gate is not None:
			released = gate.wait_for_release()
		elif can_gate and self._hold_provider is not None:
			released = self._hold_provider(request)
		else:
			released = True
		if not released:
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
		settings = self._documents.settings
		current = settings.get(path)
		if method == 'get':
			return (404, {}) if current is None else (200, deepcopy(current))
		if (
			method.lower() != 'put' or not isinstance(body, dict)
			or 'content' not in body
		):
			return default_response(method, path, body)
		revision = None if current is None else current['revision']
		if body.get('base_revision') != revision:
			return 409, {'current': deepcopy(current)}
		document = next_settings_document(path, body['content'], current)
		updated = {**settings, path: deepcopy(document)}
		self._save_documents(replace(self._documents, settings=updated))
		return 200, deepcopy(document)

	def _respond_plugins(
		self, method: str, path: str, body: object,
	) -> tuple[int, dict[str, object]]:
		plugins = self._documents.plugins
		if method == 'get' and path == PLUGIN_LIST_PATH:
			return 200, {'plugins': deepcopy(list(plugins.values()))}
		name = unquote(path[len(PLUGIN_LIST_PATH) + 1:])
		if not name:
			return _UNAVAILABLE, {}
		if method == 'put' and isinstance(body, dict) and body.get('name') == name:
			updated = {**plugins, name: deepcopy(body)}
			self._save_documents(replace(self._documents, plugins=updated))
			return 200, deepcopy(body)
		if method == 'delete':
			updated = plugins.copy()
			updated.pop(name, None)
			self._save_documents(replace(self._documents, plugins=updated))
			return 204, {}
		return _UNAVAILABLE, {}

	def _save_documents(self, documents: SyncDocuments) -> None:
		if self._document_store is not None:
			self._document_store.save(documents)
		self._documents = documents


def next_settings_document(
	path: str, content: object, previous: dict[str, object] | None,
) -> dict[str, object]:
	"""Apply the fake server's revision rule to a write or scenario change."""
	status, document = default_response('put', path, {'content': content})
	if status != 200:
		raise ValueError('Unknown settings document path')
	if previous is not None:
		document['revision'] = int(previous['revision']) + 1
	return document
