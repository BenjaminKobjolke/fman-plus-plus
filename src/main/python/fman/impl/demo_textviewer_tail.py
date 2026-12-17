"""Capture real tail-mode states for the feature-tail recording."""

from dataclasses import dataclass
from enum import Enum
import logging
import os
from pathlib import Path
import time
from typing import TYPE_CHECKING, Callable, Optional

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtWidgets import QApplication, QPlainTextEdit, QWidget

if TYPE_CHECKING:
	# The connector is a demos-only dependency, so do not import it at runtime.
	from automated_screenshot_connector import DemoClient
	from fman.impl.plugins import PluginSupport
	from fman.impl.scripting.automation import AutomationActions


POLL_INTERVAL_MS = 50
STATE_TIMEOUT_S = 10
PAINT_SETTLE_MS = 50
MISSING_FILE_MS = 650
OPEN_WRITER_MARKER = 'DEMO-TAIL-OPEN-WRITER-FLUSHED'
RECREATED_MARKER = 'DEMO-TAIL-RECREATED-FILE'
TAIL_STILL_NAMES = (
	'tail-initial', 'tail-open-writer-flushed', 'tail-recreated',
)


class TailDemoPhase(Enum):
	CAPTURE = 'capture'


@dataclass(frozen=True)
class _RunState:
	path: Path
	phase: str
	deadline: float
	ready_at: float = 0


class ObserveTailDemo(QObject):
	"""Own the demo log writer and observe only text the mounted viewer shows."""

	def __init__(self, window: QWidget, client: 'DemoClient',
			screenshots: 'AutomationActions',
			advance: Callable[[], None], fail: Callable[[], None],
			plugin_support: 'PluginSupport',
			expected_path: Optional[Path] = None) -> None:
		super().__init__(window)
		self._window = window
		self._client = client
		self._screenshots = screenshots
		self._advance = advance
		self._fail = fail
		self._plugin_support = plugin_support
		self._expected_path = expected_path
		self._viewer: Optional[QPlainTextEdit] = None
		self._writer = None
		self._state: Optional[_RunState] = None
		self._settling = False
		self._pending_capture = None
		self._closed = False
		self._timer = QTimer(self)
		self._timer.setInterval(POLL_INTERVAL_MS)
		self._timer.timeout.connect(self._check)
		self._settle_timer = QTimer(self)
		self._settle_timer.setSingleShot(True)
		self._settle_timer.timeout.connect(self._paint_settled)
		app = QApplication.instance()
		if app is not None:
			app.aboutToQuit.connect(self.close)

	def run(self, phase: TailDemoPhase) -> None:
		if phase is not TailDemoPhase.CAPTURE:
			self._fail_run('unsupported tail demo phase %r', phase)
			return
		try:
			self._viewer = self._find_viewer()
			path = self._fixture_path()
			self._validate_viewer(path)
			self._state = _RunState(path, 'initial', time.monotonic() + STATE_TIMEOUT_S)
			if not self._at_end():
				self._timer.start()
				return
			self._capture_after_paint(TAIL_STILL_NAMES[0], self._append_open_writer)
		except Exception:
			self._fail_run('could not start tail demo observation', exc_info=True)

	def close(self) -> None:
		if self._closed:
			return
		self._closed = True
		self._timer.stop()
		self._settle_timer.stop()
		self._pending_capture = None
		writer, self._writer = self._writer, None
		try:
			if writer is not None:
				writer.close()
		finally:
			self._state = None

	def _fixture_path(self) -> Path:
		if self._expected_path is not None:
			return self._expected_path.resolve()
		return (self._scratch_root() / '9-left' / 'service.log').resolve()

	@staticmethod
	def _scratch_root() -> Path:
		return Path(os.environ.get('FMAN_DEMO_SCRATCH', r'D:\fman-demo')).resolve()

	def _find_viewer(self) -> QPlainTextEdit:
		panes = self._plugin_support.get_panes()
		if not panes:
			raise ValueError('the left pane is unavailable')
		viewer = panes[0].get_mounted_widget()
		if not isinstance(viewer, QPlainTextEdit):
			raise ValueError('the left pane does not contain a mounted text viewer')
		return viewer

	def _validate_viewer(self, path: Path) -> None:
		viewer = self._viewer
		if viewer is None:
			raise ValueError('the mounted text viewer is unavailable')
		viewer_path = Path(viewer._path).resolve()
		if viewer_path != path or path.name.casefold() != 'service.log':
			raise ValueError('the viewer is not showing the launcher-owned service.log')
		# Later phases delete this file, so an injected path must pass too.
		if not path.is_relative_to(self._scratch_root() / '9-left'):
			raise ValueError('service.log is outside the demo 9 left folder')
		watcher = viewer._watcher
		if not viewer._tail or watcher is None or not watcher.isActive():
			raise ValueError('tail mode and its file polling timer must be active')
		if not path.is_file():
			raise ValueError('the launcher-owned service.log does not exist')

	def _check(self) -> None:
		if self._closed or self._settling:
			return
		state = self._state
		if state is None or self._viewer is None:
			return
		try:
			if time.monotonic() >= state.deadline:
				self._fail_run('timed out waiting for tail demo state %s', state.phase)
				return
			self._observe(state)
		except Exception:
			self._fail_run('tail demo observation failed in phase %s', state.phase,
				exc_info=True)

	def _observe(self, state: _RunState) -> None:
		if state.phase == 'initial':
			if self._at_end():
				self._capture_after_paint(
					TAIL_STILL_NAMES[0], self._append_open_writer)
		elif state.phase == 'open-writer':
			if self._shows_at_end(OPEN_WRITER_MARKER):
				self._capture_after_paint(
					TAIL_STILL_NAMES[1], self._remove_and_recreate)
		elif state.phase == 'missing':
			if time.monotonic() >= state.ready_at:
				self._recreate_file()
		elif state.phase == 'recreated':
			if self._shows_at_end(RECREATED_MARKER):
				self._capture_after_paint(TAIL_STILL_NAMES[2], self._finish)

	def _shows_at_end(self, marker: str) -> bool:
		viewer = self._viewer
		return (
			viewer is not None and marker in viewer.toPlainText()
			and self._at_end()
		)

	def _at_end(self) -> bool:
		viewer = self._viewer
		return viewer is not None and (
			viewer.verticalScrollBar().value()
			== viewer.verticalScrollBar().maximum()
		)

	def _capture_after_paint(self, name: str, continuation: Callable[[], None]) -> None:
		self._timer.stop()
		self._settling = True
		self._pending_capture = name, continuation
		self._settle_timer.start(PAINT_SETTLE_MS)

	def _paint_settled(self) -> None:
		pending, self._pending_capture = self._pending_capture, None
		if pending is not None:
			self._capture(*pending)

	def _capture(self, name: str, continuation: Callable[[], None]) -> None:
		if self._closed:
			return
		try:
			self._client.send_screenshot(
				name, png=self._screenshots.screenshot_png(),
			)
			self._settling = False
			continuation()
		except Exception:
			self._fail_run('could not capture tail demo still %s', name, exc_info=True)

	def _append_open_writer(self) -> None:
		state = self._state
		if state is None:
			return
		self._writer = state.path.open('a', encoding='utf-8', newline='\n')
		self._writer.write(OPEN_WRITER_MARKER + '\n')
		self._writer.flush()
		self._state = _RunState(
			state.path, 'open-writer', time.monotonic() + STATE_TIMEOUT_S,
		)
		self._timer.start()

	def _remove_and_recreate(self) -> None:
		state = self._state
		if state is None:
			return
		writer, self._writer = self._writer, None
		if writer is not None:
			writer.close()
		state.path.unlink()
		self._state = _RunState(
			state.path, 'missing', time.monotonic() + STATE_TIMEOUT_S,
			time.monotonic() + MISSING_FILE_MS / 1000,
		)
		self._timer.start()

	def _recreate_file(self) -> None:
		state = self._state
		if state is None:
			return
		if state.path.exists():
			raise ValueError('service.log reappeared before the missing-path interval')
		state.path.write_text(RECREATED_MARKER + '\n', encoding='utf-8')
		self._state = _RunState(
			state.path, 'recreated', time.monotonic() + STATE_TIMEOUT_S,
		)

	def _finish(self) -> None:
		self.close()
		self._advance()

	def _fail_run(self, message: str, *args, exc_info: bool = False) -> None:
		logging.getLogger(__name__).error(message, *args, exc_info=exc_info)
		try:
			self.close()
		except Exception:
			logging.getLogger(__name__).exception(
				'could not close the tail demo writer cleanly')
		finally:
			self._fail()
