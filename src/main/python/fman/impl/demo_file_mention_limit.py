"""Capture real settled FileMention progress for the focused large-folder demos."""

from dataclasses import dataclass
import logging
import os
from pathlib import Path
import sys
import time
from typing import Callable, Optional

from automated_screenshot_connector import DemoClient
from PyQt5.QtCore import QProcess, QObject, QTimer
from PyQt5.QtWidgets import QApplication, QWidget

from fman.url import as_human_readable, as_url
from fman.impl.demo_file_mention_steps import (
	CaptureFileMentionResult, FILE_COUNT, FileMentionExpectation,
	FileMentionSnapshot, FileMentionStep, OpenFileMentionSearch,
	PrepareFileMentionDemo, expected_progress_text, is_settled_file_mention,
)
from fman.impl.plugins import PluginSupport
from fman.impl.scripting.automation import AutomationActions
from fman.impl.util.qt.key_events import post_chord


PREPARE_TIMEOUT_S = 60
LISTING_TIMEOUT_S = 25
SEARCH_TIMEOUT_S = 180
SEARCH_OPEN_TIMEOUT_S = 30
HEARTBEAT_S = 20
POLL_INTERVAL_MS = 250


@dataclass(frozen=True)
class _RunOptions:
	expectation: FileMentionExpectation
	left_root: Path
	profile: Path


class FileMentionLimitDemo(QObject):
	"""Own the asynchronous fixture worker and bounded Qt observation timers."""

	def __init__(self, window: QWidget, client: DemoClient,
			screenshots: AutomationActions, advance: Callable[[], None],
			fail: Callable[[], None], plugin_support: PluginSupport) -> None:
		super().__init__(window)
		self._window = window
		self._client = client
		self._screenshots = screenshots
		self._advance = advance
		self._fail = fail
		self._plugin_support = plugin_support
		self._options: Optional[_RunOptions] = None
		self._phase: Optional[str] = None
		self._expectation: Optional[FileMentionExpectation] = None
		self._deadline = 0.0
		self._last_heartbeat = 0.0
		self._last_snapshot: Optional[FileMentionSnapshot] = None
		self._process: Optional[QProcess] = None
		self._timer = QTimer(self)
		self._timer.setInterval(POLL_INTERVAL_MS)
		self._timer.timeout.connect(self._poll)
		app = QApplication.instance()
		if app is not None:
			app.aboutToQuit.connect(self.stop)

	def run(self, step: FileMentionStep) -> None:
		if isinstance(step, PrepareFileMentionDemo):
			self.prepare(step)
		elif isinstance(step, OpenFileMentionSearch):
			self.open_search(step)
		else:
			self.capture_result(step)

	def prepare(self, step: PrepareFileMentionDemo) -> None:
		try:
			expectation = next(
				candidate for candidate in FileMentionExpectation
				if candidate.demo_id == step.demo_id
			)
		except StopIteration:
			self._fail_run('unsupported demo id %s', step.demo_id)
			return
		pane = self._plugin_support.get_panes()[0]
		self._options = _RunOptions(
			expectation,
			Path(as_human_readable(pane.get_path())),
			Path(os.environ['FMAN_DATA_DIRECTORY']),
		)
		self._phase = 'preparing'
		self._deadline = time.monotonic() + PREPARE_TIMEOUT_S
		self._last_heartbeat = time.monotonic()
		self._process = QProcess(self)
		self._process.finished.connect(self._worker_finished)
		self._process.errorOccurred.connect(self._worker_error)
		script = Path(os.getcwd()) / 'tools/create_media/seed_file_mention_demo.py'
		self._process.start(sys.executable, [
			str(script), str(step.demo_id), str(self._options.left_root),
			str(self._options.profile),
		])
		self._timer.start()

	def capture_result(self, step: CaptureFileMentionResult) -> None:
		self._expectation = step.expectation
		self._phase = 'search'
		self._deadline = time.monotonic() + SEARCH_TIMEOUT_S
		self._last_heartbeat = time.monotonic()
		self._last_snapshot = None
		self._timer.start()
		self._poll()

	def open_search(self, step: OpenFileMentionSearch) -> None:
		self._expectation = step.expectation
		self._phase = 'search_opening'
		self._deadline = time.monotonic() + SEARCH_OPEN_TIMEOUT_S
		self._last_heartbeat = time.monotonic()
		self._last_snapshot = None
		self._timer.start()
		self._window.activateWindow()
		self._window.raise_()
		pane = self._plugin_support.get_panes()[0]
		view = pane._widget._view_mode.visible_view()
		view.setFocus()
		post_chord(QApplication.focusWidget() or view, 'Ctrl+P')

	def stop(self) -> None:
		self._timer.stop()
		process = self._process
		self._process = None
		if process is None or process.state() == QProcess.NotRunning:
			return
		process.terminate()
		if not process.waitForFinished(1500):
			process.kill()
			process.waitForFinished(1500)

	def _worker_finished(self, exit_code: int, exit_status) -> None:
		if self._phase != 'preparing':
			return
		process = self._process
		self._process = None
		if process is None or exit_code != 0 or exit_status != QProcess.NormalExit:
			worker_error = (
				bytes(process.readAllStandardError()).decode('utf-8', 'replace').strip()
				if process is not None else ''
			)
			self._fail_run(
				'fixture worker failed (exit code %s, status %s): %s',
				exit_code, exit_status, worker_error,
			)
			return
		options = self._options
		if options is None:
			self._fail_run('fixture worker completed without run options')
			return
		pane = self._plugin_support.get_panes()[0]
		large_folder = options.left_root / 'large'
		pane.set_path(as_url(str(large_folder)))
		self._phase = 'listing'
		self._deadline = time.monotonic() + LISTING_TIMEOUT_S
		self._last_heartbeat = time.monotonic()
		self._timer.start()

	def _worker_error(self, error) -> None:
		if self._phase == 'preparing':
			self._fail_run('fixture worker error: %s', error)

	def _poll(self) -> None:
		phase = self._phase
		if phase is None:
			self._timer.stop()
			return
		now = time.monotonic()
		if now - self._last_heartbeat >= HEARTBEAT_S:
			self._capture(self._waiting_name())
			self._last_heartbeat = now
		if phase == 'preparing':
			if now >= self._deadline:
				self._fail_run(
					'fixture preparation exceeded %s seconds', PREPARE_TIMEOUT_S)
		elif phase == 'listing':
			self._poll_listing(now)
		elif phase == 'search_opening':
			self._poll_search_opening(now)
		else:
			self._poll_result(now)

	def _poll_listing(self, now: float) -> None:
		if self._listing_ready():
			pane = self._plugin_support.get_panes()[0]
			self._window.activateWindow()
			self._window.raise_()
			QApplication.setActiveWindow(self._window)
			pane._widget._view_mode.visible_view().setFocus()
			self._capture(self._prefix() + '-listing')
			self._finish_phase()
		elif now >= self._deadline:
			self._fail_run('pane listing did not reach %s rows', FILE_COUNT)

	def _poll_search_opening(self, now: float) -> None:
		snapshot = self._current_snapshot()
		self._last_snapshot = snapshot
		if snapshot is not None and self._is_goto_popup(snapshot):
			self._finish_phase()
		elif now >= self._deadline:
			self._fail_run(
				'FileMention popup did not open' if snapshot is None
				else 'FileMention query did not reach @file_')

	def _poll_result(self, now: float) -> None:
		snapshot = self._current_snapshot()
		self._last_snapshot = snapshot
		expectation = self._expectation
		if snapshot is not None and expectation is not None:
			if is_settled_file_mention(
				snapshot, expectation, title=self._file_mention_title(),
				query='@file_', expected_text=expected_progress_text(expectation),
			):
				self._capture(self._prefix() + '-result')
				self._finish_phase()
				return
		if now >= self._deadline:
			self._fail_run('FileMention result did not settle before timeout')

	def _finish_phase(self) -> None:
		self._phase = None
		self._timer.stop()
		self._advance()

	@staticmethod
	def _is_goto_popup(snapshot: FileMentionSnapshot) -> bool:
		from fman import translate
		from fman.localization_keys import GOTO_TITLE

		return snapshot.title == translate(GOTO_TITLE) and snapshot.query == ''

	@staticmethod
	def _file_mention_title() -> str:
		from fman import translate
		from fman.localization_keys import FILE_MENTION_TITLE

		return translate(FILE_MENTION_TITLE)

	def _listing_ready(self) -> bool:
		options = self._options
		if options is None:
			return False
		pane = self._plugin_support.get_panes()[0]
		actual_path = os.path.normcase(os.path.normpath(
			as_human_readable(pane.get_path())))
		wanted_path = os.path.normcase(os.path.normpath(
			str(options.left_root / 'large')))
		view = pane._widget._view_mode.visible_view()
		return actual_path == wanted_path and view.model().rowCount() == FILE_COUNT

	def _current_snapshot(self) -> Optional[FileMentionSnapshot]:
		from fman.impl.quicksearch import Quicksearch
		popups = self._window.findChildren(Quicksearch)
		popup = next(
			(candidate for candidate in popups if candidate.isVisible()), None)
		if popup is None:
			return None
		progress_row = getattr(popup, '_progress_row', None)
		progress_label = getattr(popup, '_progress_label', None)
		progress = getattr(popup, '_progress', None)
		return FileMentionSnapshot(
			title=popup._header.text(),
			query=popup._query.text(),
			progress_row_visible=bool(progress_row and progress_row.isVisible()),
			progress_label_visible=bool(
				progress_label and progress_label.isVisible()),
			busy_visible=bool(progress and progress.isVisible()),
			progress_text=progress_label.text() if progress_label else '',
		)

	def _prefix(self) -> str:
		if self._expectation is not None:
			return self._expectation.prefix
		if self._options is not None:
			return self._options.expectation.prefix
		return 'file-mention-demo'

	def _waiting_name(self) -> str:
		return self._prefix() + '-waiting'

	def _capture(self, name: str) -> None:
		self._client.send_screenshot(name, png=self._screenshots.screenshot_png())

	def _fail_run(self, message: str, *args) -> None:
		self._capture(self._prefix() + '-timeout')
		logging.getLogger(__name__).error(
			message + '; last FileMention state: %r', *args, self._last_snapshot,
		)
		self.stop()
		self._phase = None
		self._fail()
