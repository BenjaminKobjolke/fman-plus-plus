"""Record desktop sync evidence from workers and the Qt application."""

from collections.abc import Callable
from threading import Event, Lock, get_ident
from time import monotonic
from typing import TYPE_CHECKING

from PyQt5.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt5.QtWidgets import QMessageBox

from fman.impl.app_error_report import _redact

from .driver_sync_names import (
	SyncCommandEvent, SyncDialog, SyncHoldPhase, SyncPreparation, SyncRequest,
	SyncRuntimeState, SyncScenario, SyncStartup,
)
from .driver_sync_store import (
	SyncDocuments, SyncStateStore, document_revisions, settings_revision_key,
)
from .fake_api import DEMO_TOKEN

if TYPE_CHECKING:
	from fman.impl.application_context import DevelopmentApplicationContext


_SYNC_COMMANDS = frozenset(('SyncPlugins', 'SyncSettings'))
_COMMAND_START, _COMMAND_END = 'start', 'end'
_HOLD_TIMEOUT_S = 60
_CONTROL_POLL_INTERVAL_S = .05


class SyncObserver(QObject):
	"""Serialize private observations and sample the UI on the Qt thread."""

	_startup_ready = pyqtSignal()

	def __init__(
		self, context: 'DevelopmentApplicationContext', store: SyncStateStore,
		state: SyncRuntimeState, close_fixture: Callable[[], None],
	) -> None:
		super().__init__()
		self._context = context
		self._store = store
		self._state = state
		self._close_fixture = close_fixture
		self._lock = Lock()
		self._running: dict[tuple[int, str], list[int]] = {}
		self._finished: set[str] = set()
		self._shutdown = Event()

	def start(self) -> None:
		self._startup_ready.connect(self._capture_startup_ui, Qt.QueuedConnection)
		self._context.command_callback.add_listener(self)
		self._context.app.installEventFilter(self)
		self._context.app.aboutToQuit.connect(self._close)
		try:
			self._store.save(self._state)
		except Exception:
			self._close()
			raise

	def before_command(self, name: str) -> None:
		if name not in _SYNC_COMMANDS:
			return
		with self._lock:
			if self._shutdown.is_set():
				return
			sequence = len(self._state.commands) + 1
			self._running.setdefault((get_ident(), name), []).append(sequence)
			self._state.commands.append(
				SyncCommandEvent(name, _COMMAND_START, sequence, sequence),
			)
			self._store.save(self._state)

	def after_command(self, name: str) -> None:
		if name not in _SYNC_COMMANDS:
			return
		with self._lock:
			key = (get_ident(), name)
			if self._shutdown.is_set() or key not in self._running:
				return
			pending = self._running[key]
			invocation = pending.pop()
			if not pending:
				del self._running[key]
			self._state.commands.append(SyncCommandEvent(
				name, _COMMAND_END, len(self._state.commands) + 1, invocation,
			))
			awaiting_startup = self._finished != _SYNC_COMMANDS
			self._finished.add(name)
			self._store.save(self._state)
			if awaiting_startup and self._finished == _SYNC_COMMANDS:
				self._startup_ready.emit()

	def record_request(
		self, method: str, path: str, response: dict[str, object],
	) -> None:
		request = SyncRequest.for_path(path)
		if request is None:
			return
		with self._lock:
			if self._shutdown.is_set():
				return
			counter = f'{request.value}:{method}'
			counts = self._state.request_counts
			counts[counter] = counts.get(counter, 0) + 1
			revision = response.get('revision')
			if request is SyncRequest.SETTINGS and type(revision) is int:
				kind = settings_revision_key(response)
				if kind is not None:
					revisions = self._state.document_revisions
					revisions[kind] = max(revision, revisions.get(kind, 0))
			self._store.save(self._state)

	def prepare(self, apply_scenario: Callable[[SyncScenario], SyncDocuments]) -> None:
		with self._lock:
			if self._shutdown.is_set():
				return
			request = self._store.read_control(self._state.start_id).preparation
			if request is None or (
				self._state.preparation is not None
				and self._state.preparation.request_id == request.request_id
			):
				return
			if self._state.startup is None:
				error = 'Sync fixture preparation requires completed startup sync.'
			elif self._running:
				error = 'Cannot prepare while a sync command is running.'
			else:
				try:
					documents = apply_scenario(request.scenario)
					self._state.document_revisions = document_revisions(documents)
				except (OSError, RuntimeError, ValueError) as failure:
					error = _safe_ui_text(str(failure))
				else:
					error = None
			self._state.preparation = SyncPreparation(request.request_id, error)
			self._store.save(self._state)

	def wait_for_request(self, request: SyncRequest) -> bool:
		"""Block only the worker that claims the current start's matching hold."""
		with self._lock:
			if self._shutdown.is_set():
				return False
			hold = self._store.read_control(self._state.start_id).hold
			if (
				hold is None or hold.target is not request
				or hold.request_id == self._state.hold_id
				or self._state.hold is SyncHoldPhase.HELD
			):
				return True
			self._state.hold_id = hold.request_id
			self._state.hold = SyncHoldPhase.HELD
			self._store.save(self._state)

		phase = self._wait_for_release(hold.request_id)
		with self._lock:
			if self._shutdown.is_set():
				return False
			self._state.hold = phase
			self._store.save(self._state)
			return phase is SyncHoldPhase.RELEASED

	def _wait_for_release(self, request_id: str) -> SyncHoldPhase:
		deadline = monotonic() + _HOLD_TIMEOUT_S
		while not self._shutdown.is_set():
			remaining = deadline - monotonic()
			if remaining <= 0:
				return SyncHoldPhase.TIMED_OUT
			try:
				hold = self._store.read_control(self._state.start_id).hold
			except PermissionError:
				# Keep the hold active across a temporary sharing denial.
				pass
			else:
				if hold is None or hold.request_id != request_id:
					return SyncHoldPhase.RELEASED
			self._shutdown.wait(min(remaining, _CONTROL_POLL_INTERVAL_S))
		return SyncHoldPhase.CANCELLED

	def eventFilter(self, watched: QObject, event: QEvent) -> bool:
		if event.type() == QEvent.Show and isinstance(watched, QMessageBox):
			dialog = SyncDialog(
				_safe_ui_text(watched.windowTitle()), _safe_ui_text(watched.text()),
				_safe_ui_text(watched.informativeText()),
				_safe_ui_text(watched.detailedText()),
			)
			with self._lock:
				if not self._shutdown.is_set():
					self._state.dialogs.append(dialog)
					self._store.save(self._state)
		return False

	def _capture_startup_ui(self) -> None:
		window = self._context.main_window
		message_id = window.get_status_snapshot().message_id
		history = [_safe_ui_text(text) for text in window.get_status_history()]
		with self._lock:
			if not self._shutdown.is_set():
				self._state.startup = SyncStartup(
					message_id, history, message_id <= len(history),
					len(self._state.dialogs),
				)
				self._store.save(self._state)

	def _close(self) -> None:
		try:
			with self._lock:
				self._shutdown.set()
				if self._state.hold is SyncHoldPhase.HELD:
					self._state.hold = SyncHoldPhase.CANCELLED
					self._store.save(self._state)
		finally:
			self._context.command_callback.remove_listener(self)
			self._context.app.removeEventFilter(self)
			self._context.app.aboutToQuit.disconnect(self._close)
			self._startup_ready.disconnect(self._capture_startup_ui)
			self._close_fixture()


def _safe_ui_text(text: str) -> str:
	return _redact(text.replace(DEMO_TOKEN, '<redacted>'))
