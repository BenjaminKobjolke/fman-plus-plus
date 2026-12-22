"""Drive and capture the real locked-file delete message for two demos."""

import logging
import os
import time

from PyQt5.QtCore import QItemSelectionModel, QTimer
from PyQt5.QtWidgets import QApplication, QLabel, QMessageBox

from fman.url import as_url
from fman.impl.demo_locked_delete_fixture import LockedDeleteFixture
from fman.impl.demo_scripts_locked_delete import RunLockedDeleteDemo
from fman.impl.util.qt.key_events import post_chord


POLL_INTERVAL_MS = 100
STATE_TIMEOUT_S = 20
LOCKED_DELETE_HELPER_ENV = 'FMAN_LOCK_DEMO_HELPER'


class LockedDeleteDemo:
	"""Advance only after each actual confirmation or locker state appears."""

	def __init__(self, window, client, screenshots, advance, fail,
			plugin_support):
		self._window = window
		self._client = client
		self._screenshots = screenshots
		self._advance = advance
		self._fail = fail
		self._plugin_support = plugin_support
		self._timer = QTimer(window)
		self._timer.setInterval(POLL_INTERVAL_MS)
		self._timer.timeout.connect(self._poll)
		self._fixture = None
		self._step = None
		self._phase = None
		self._deadline = 0
		self._dialog = None
		self._app = QApplication.instance()
		if self._app is not None:
			self._app.aboutToQuit.connect(self.close)

	def run(self, step: RunLockedDeleteDemo):
		try:
			helper = os.environ[LOCKED_DELETE_HELPER_ENV]
			self._fixture = LockedDeleteFixture(helper)
			self._step = step
			self._fixture.begin(step.locker_count)
			self._wait_for('helpers-ready')
		except Exception as error:
			self._fail_run('Could not prepare locked-delete demo: %s', error)

	def close(self):
		self._timer.stop()
		dialog = self._dialog or self._visible_dialog()
		if dialog is not None and dialog.isVisible():
			dialog.close()
		self._dialog = None
		if self._fixture is not None:
			try:
				self._fixture.close()
			except Exception:
				logging.getLogger(__name__).exception(
					'Locked-delete fixture cleanup failed.'
				)
				return False
			self._fixture = None
		return True

	def _wait_for(self, phase):
		self._phase = phase
		self._deadline = time.monotonic() + STATE_TIMEOUT_S
		self._timer.start()

	def _poll(self):
		try:
			if self._phase == 'helpers-ready':
				if self._fixture.is_ready():
					self._plugin_support.get_panes()[0].set_path(
						as_url(str(self._fixture.directory)))
					self._wait_for('initial-listing')
			elif self._phase == 'initial-listing':
				self._start_delete('confirm-initial')
			elif self._phase in ('confirm-initial', 'confirm-repeat', 'confirm-final'):
				self._confirm_delete()
			elif self._phase in ('error-initial', 'error-repeat'):
				self._handle_error()
			elif self._phase == 'helpers-ended':
				self._finish_release()
			elif self._phase == 'files-deleted':
				self._finish_delete()
			if self._phase is not None and time.monotonic() >= self._deadline:
				self._fail_run('Timed out in locked-delete phase %s', self._phase)
		except Exception as error:
			self._fail_run('Locked-delete phase %s failed: %s', self._phase, error)

	def _start_delete(self, confirm_phase):
		pane = self._plugin_support.get_panes()[0]
		view = pane._widget.get_file_view()
		model = view.model()
		indexes = [model.find(as_url(str(path))) for path in self._fixture.files]
		if not all(index.isValid() for index in indexes):
			return
		view.clearSelection()
		for index in indexes:
			view.selectionModel().select(
				index, QItemSelectionModel.Select | QItemSelectionModel.Rows)
		view.setCurrentIndex(indexes[0])
		view.setFocus()
		post_chord(view, 'F8' if self._step.mode == 'trash' else 'Shift+Delete')
		self._wait_for(confirm_phase)

	def _visible_dialog(self):
		dialogs = list(self._window.findChildren(QMessageBox))
		dialogs.extend(
			widget for widget in QApplication.topLevelWidgets()
			if isinstance(widget, QMessageBox) and widget not in dialogs
		)
		return next((dialog for dialog in dialogs if dialog.isVisible()), None)

	def _confirm_delete(self):
		dialog = self._visible_dialog()
		if dialog is None:
			return
		self._dialog = dialog
		self._dialog = None
		default_button = dialog.defaultButton()
		if default_button is None:
			raise RuntimeError('Delete confirmation has no default action.')
		default_button.click()
		if self._phase == 'confirm-final':
			self._wait_for('files-deleted')
		else:
			self._wait_for('error-initial' if self._phase == 'confirm-initial'
				else 'error-repeat')

	@staticmethod
	def _fit_to_message(dialog):
		for message_label in dialog.findChildren(QLabel):
			message_label.setWordWrap(True)
		dialog.adjustSize()
		screen = dialog.screen()
		if screen is not None:
			width = int(screen.availableGeometry().width() * 0.9)
			dialog.setMinimumWidth(width)
			dialog.resize(max(dialog.width(), width), dialog.height())
			dialog.adjustSize()

	def _handle_error(self):
		dialog = self._visible_dialog()
		if dialog is None:
			return
		self._dialog = dialog
		self._fit_to_message(dialog)
		message = dialog.text() + '\n' + dialog.informativeText()
		for child, _ in self._fixture._children:
			if str(child.pid) not in message:
				raise RuntimeError('The real error did not name owned locker PID %s.'
					% child.pid)
		if 'unsaved' not in message.casefold():
			raise RuntimeError('The real error omitted the unsaved-work warning.')
		close_button = next((
			button for button in dialog.buttons()
			if button.text().replace('&', '') == 'Close'
		), None)
		end_label = 'End process' if self._step.locker_count == 1 else 'End all'
		end_button = next((
			button for button in dialog.buttons()
			if button.text().replace('&', '') == end_label
		), None)
		if (close_button is None or end_button is None
				or dialog.defaultButton() != close_button):
			raise RuntimeError('The real error buttons or Close default did not match.')
		prefix = 'locked-delete-%s-%s' % (self._step.mode,
			'single' if self._step.locker_count == 1 else 'multiple')
		if self._phase == 'error-initial':
			self._capture(prefix + '-error')
			self._require_owned_lockers()
			close_button.click()
			self._capture(prefix + '-closed')
			if not all(path.exists() for path in self._fixture.files):
				raise RuntimeError('Closing the locker offer deleted a fixture file.')
			if any(child.poll() is not None
					for child, _ in self._fixture._children):
				raise RuntimeError('Closing the offer unexpectedly ended a locker.')
			self._start_delete('confirm-repeat')
		else:
			self._capture(prefix + '-end-offer')
			self._require_owned_lockers()
			end_button.click()
			self._wait_for('helpers-ended')

	def _require_owned_lockers(self):
		from core.fs.local.lock_finder import find_locking_processes

		paths = [str(path) for path in self._fixture.files]
		self._fixture.require_owned_lockers(
			process.pid for process in find_locking_processes(paths, paths))

	def _finish_release(self):
		if any(child.poll() is None for child, _ in self._fixture._children):
			return
		if not all(path.exists() for path in self._fixture.files):
			raise RuntimeError('Ending lockers unexpectedly deleted a fixture file.')
		prefix = 'locked-delete-%s-%s' % (self._step.mode,
			'single' if self._step.locker_count == 1 else 'multiple')
		self._capture(prefix + '-released')
		self._start_delete('confirm-final')

	def _finish_delete(self):
		if any(path.exists() for path in self._fixture.files):
			return
		prefix = 'locked-delete-%s-%s' % (self._step.mode,
			'single' if self._step.locker_count == 1 else 'multiple')
		self._capture(prefix + '-deleted')
		if not self.close():
			self._fail_run('Locked-delete fixture cleanup failed after deletion.')
			return
		self._phase = None
		self._advance()

	def _capture(self, name):
		self._client.send_screenshot(name, png=self._screenshots.screenshot_png())

	def _fail_run(self, message, *args):
		self._timer.stop()
		try:
			if self._phase is not None:
				self._capture('locked-delete-diagnostic-' + self._phase)
		except Exception:
			logging.getLogger(__name__).exception(
				'Could not capture locked-delete failure state.')
		visible = [
			(type(widget).__name__, widget.windowTitle(),
				widget.text() if isinstance(widget, QMessageBox) else '')
			for widget in QApplication.topLevelWidgets() if widget.isVisible()
		]
		logging.getLogger(__name__).error(
			'Locked-delete visible top-level widgets at failure: %r', visible)
		logging.getLogger(__name__).error(message, *args)
		self.close()
		self._phase = None
		self._fail()
