"""Wait for and capture the real command-error reporting UI in demo 60."""

from dataclasses import dataclass
from enum import Enum
import logging
import time
from typing import Any, Callable, Optional, Tuple

import fman
from PyQt5.QtCore import QObject, QTimer, Qt
from PyQt5.QtWidgets import QApplication, QAbstractButton, QMessageBox, QWidget

from fman.impl.ui_command_error_names import RECORDING_ERROR_MARKER
from fman.localization_keys import ERROR_REPORT_SEND, ERROR_REPORT_SENT


WAIT_INTERVAL_MS = 50
STATE_TIMEOUT_S = 10


class CommandErrorState(Enum):
	DIALOG = 'dialog'
	DISMISSED = 'dismissed'
	SEND_FOCUSED = 'send_focused'
	SENT = 'sent'


@dataclass(frozen=True)
class CaptureCommandErrorState:
	state: CommandErrorState
	still_name: str
	timeout_s: float = STATE_TIMEOUT_S


class CommandErrorDemo(QObject):
	"""Poll visible Qt state without inventing dialogs or delivery feedback."""

	def __init__(self, window, client, screenshots, advance, fail):
		super().__init__(window)
		self._window: QWidget = window
		self._client: Any = client
		self._screenshots: Any = screenshots
		self._advance: Callable[[], None] = advance
		self._fail: Callable[[], None] = fail
		self._step: Optional[CaptureCommandErrorState] = None
		self._deadline: Optional[float] = None
		self._timer = QTimer(self)
		self._timer.setInterval(WAIT_INTERVAL_MS)
		self._timer.timeout.connect(self._check)

	def capture(self, state: CommandErrorState, still_name: str,
			timeout_s: float = STATE_TIMEOUT_S) -> None:
		self._step = CaptureCommandErrorState(state, still_name, timeout_s)
		self._deadline = time.monotonic() + timeout_s
		self._check()

	def _check(self) -> None:
		if self._step is None:
			return
		deadline = self._deadline
		if deadline is None:
			return
		if self._ready():
			self._timer.stop()
			self._client.send_screenshot(
				self._step.still_name,
				png=self._screenshots.screenshot_png(),
			)
			self._step = None
			self._advance()
		elif time.monotonic() >= deadline:
			self._timer.stop()
			logging.getLogger(__name__).error(
				'Timed out waiting for command-error demo state %s.',
				self._step.state.value,
			)
			self._step = None
			self._fail()
		else:
			self._timer.start()

	def _ready(self) -> bool:
		step = self._step
		if step is None:
			return False
		match = self._find_fixture_dialog()
		if step.state is CommandErrorState.DIALOG:
			return match is not None
		if step.state is CommandErrorState.DISMISSED:
			return match is None
		if step.state is CommandErrorState.SEND_FOCUSED:
			if match is None:
				return False
			return self._focus_send_report(*match)
		if step.state is CommandErrorState.SENT:
			status = self._window.get_status_snapshot()
			return (
				status.active
				and status.current_text == fman.translate(ERROR_REPORT_SENT)
			)
		return False

	def _find_fixture_dialog(self) -> Optional[Tuple[QMessageBox, QAbstractButton]]:
		for dialog in self._window.findChildren(QMessageBox):
			if not dialog.isVisible():
				continue
			content = '\n'.join((
				dialog.text(), dialog.informativeText(), dialog.detailedText(),
			))
			if RECORDING_ERROR_MARKER not in content:
				continue
			button = dialog.button(QMessageBox.Apply)
			if button is None or not button.isVisible() or not button.isEnabled():
				continue
			if button.text().replace('&', '') != fman.translate(ERROR_REPORT_SEND):
				continue
			dialog.setMinimumWidth(1100)
			dialog.adjustSize()
			return dialog, button
		return None

	@staticmethod
	def _focus_send_report(dialog: QMessageBox, button: QAbstractButton) -> bool:
		if not dialog.isVisible() or not button.isVisible() or not button.isEnabled():
			return False
		button.setFocus(Qt.OtherFocusReason)
		return QApplication.focusWidget() is button
