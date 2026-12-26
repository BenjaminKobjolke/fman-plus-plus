"""Observe the real manual-sync UI while the disposable fake holds a request."""

import logging
from collections.abc import Callable, Iterator
from threading import Event
from time import monotonic
from typing import TYPE_CHECKING

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtWidgets import QApplication, QMessageBox

from fman.impl.demo_scripts_manual_sync import SyncRun, ToggleSyncDialog

if TYPE_CHECKING:
	from automated_screenshot_connector import DemoClient
	from demo_account.sync_fixture import RequestGate, SyncFixture
	from fman.impl.plugins import CommandCallback, PluginSupport
	from fman.impl.scripting.automation import AutomationActions
	from fman.impl.widgets import MainWindow


_LOG = logging.getLogger(__name__)
_POLL_INTERVAL_MS = 40
_TIMEOUT_S = 10


def _prepare_fixture() -> 'SyncFixture':
	from demo_account import prepare_sync

	return prepare_sync(changed_settings=True)


class ManualSyncDemo(QObject):
	"""Wait for visible state and command completion before advancing the player."""

	def __init__(
		self, window: 'MainWindow', client: 'DemoClient',
		screenshots: 'AutomationActions', advance: Callable[[], None],
		fail: Callable[[], None], commands: 'PluginSupport',
		command_callback: 'CommandCallback',
		*, prepare: Callable[[], 'SyncFixture'] = _prepare_fixture,
		timeout_s: float = _TIMEOUT_S,
	) -> None:
		super().__init__(window)
		self._window = window
		self._client = client
		self._screenshots = screenshots
		self._advance = advance
		self._fail = fail
		self._commands = commands
		self._callback = command_callback
		self._prepare = prepare
		self._timeout_s = timeout_s
		self._fixture: SyncFixture | None = None
		self._gate: RequestGate | None = None
		self._step: Iterator[None] | None = None
		self._ordinal = 0
		self._command_class = ''
		self._completed = Event()
		self._result_dialog: str | None = None
		self._previous_dialogs: set[QMessageBox] = set()
		self._diagnostic = ''
		self._listening = False
		self._timer = QTimer(self)
		self._timer.setInterval(_POLL_INTERVAL_MS)
		self._timer.timeout.connect(self._poll)
		QApplication.instance().aboutToQuit.connect(self.close)

	def run(self, step: SyncRun | ToggleSyncDialog) -> None:
		self._step = self._record(step)
		self._diagnostic = step.stills[0]
		self._timer.start()

	def close(self) -> None:
		self._timer.stop()
		self._step = None
		if self._gate is not None:
			self._gate.release()
			self._gate = None
		if self._listening:
			self._callback.remove_listener(self)
			self._listening = False
		dialog = self._find_result_dialog()
		if dialog is not None:
			dialog.reject()
		self._result_dialog = None
		if self._fixture is not None:
			self._fixture.close()
			self._fixture = None

	def before_command(self, name: str) -> None:
		pass

	def after_command(self, name: str) -> None:
		# The registry calls this on its worker thread.
		if name == self._command_class:
			self._completed.set()

	def _poll(self) -> None:
		try:
			if self._step is not None:
				next(self._step)
		except StopIteration:
			self._timer.stop()
			self._step = None
			self._advance()
		except Exception:
			_LOG.exception('Manual sync recording failed at %s', self._diagnostic)
			try:
				self._capture(self._diagnostic + '-diagnostic')
			except Exception:
				_LOG.exception('Could not upload the manual sync diagnostic still')
			finally:
				self.close()
				self._fail()

	def _record(self, step: SyncRun | ToggleSyncDialog) -> Iterator[None]:
		if self._fixture is None:
			self._fixture = self._prepare()
			self._callback.add_listener(self)
			self._listening = True
		self._ordinal = self._window.get_status_snapshot().message_id
		self._previous_dialogs = set(self._visible_dialogs())
		self._command_class = step.command.title().replace('_', '')
		self._completed.clear()
		is_sync = isinstance(step, SyncRun)
		self._result_dialog = step.result if is_sync and step.dialog else None
		if is_sync:
			gate = self._gate = self._fixture.arm(step.target.value)
		self._commands.run_application_command(step.command)

		if is_sync:
			start, _ = step.stills
			yield from self._wait_for(
				lambda: gate.held and self._shows_status(step.start),
				f'visible status {step.start!r} while its request is held',
			)
			self._capture(start)
			gate.release()
			self._gate = None

		self._diagnostic = step.stills[-1]
		if self._result_dialog is not None:
			yield from self._capture_and_dismiss_dialog(step.result)
		else:
			yield from self._wait_for(
				lambda: self._shows_status(step.result),
				f'visible status {step.result!r}',
			)
			self._capture(self._diagnostic)
		yield from self._wait_for(self._completed.is_set, f'{step.command} to finish')

	def _capture_and_dismiss_dialog(self, result: str) -> Iterator[None]:
		yield from self._wait_for(
			self._shows_result_dialog,
			f'dialog {result!r} with the start status cleared',
		)
		dialog = self._find_result_dialog()
		if dialog is None:
			raise RuntimeError(f'The {result!r} dialog closed before capture')
		self._capture(self._diagnostic)
		dialog.button(QMessageBox.Ok).click()
		yield from self._wait_for(
			lambda: not self._find_result_dialog(), 'the result dialog to close',
		)
		self._result_dialog = None

	def _wait_for(
		self, condition: Callable[[], bool], expected: str,
	) -> Iterator[None]:
		deadline = monotonic() + self._timeout_s
		while not condition():
			if monotonic() >= deadline:
				status = self._window.get_status_snapshot()
				dialogs = [dialog.text() for dialog in self._visible_dialogs()]
				raise TimeoutError(
					f'Expected {expected}. Observed status {status.current_text!r} '
					f'(active={status.active}, visible={status.visible}), '
					f'dialogs {dialogs!r}, command done={self._completed.is_set()}.'
				)
			yield

	def _visible_dialogs(self) -> list[QMessageBox]:
		return [
			box for box in self._window.findChildren(QMessageBox) if box.isVisible()
		]

	def _find_result_dialog(self) -> QMessageBox | None:
		if self._result_dialog is None:
			return None
		return next((
			box for box in self._visible_dialogs()
			if box not in self._previous_dialogs and box.text() == self._result_dialog
		), None)

	def _shows_result_dialog(self) -> bool:
		dialog = self._find_result_dialog()
		if dialog is None or self._window.get_status_snapshot().active:
			return False
		button = dialog.button(QMessageBox.Ok)
		return button is not None and button.isVisible() and button.isEnabled()

	def _shows_status(self, expected: str) -> bool:
		status = self._window.get_status_snapshot()
		return (
			status.visible and status.message_id > self._ordinal
			and status.current_text == expected and not self._visible_dialogs()
		)

	def _capture(self, still: str) -> None:
		self._client.send_screenshot(still, png=self._screenshots.screenshot_png())
