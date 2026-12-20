"""Focused recording of the first-run macOS setup prompt."""

import logging
import time
from dataclasses import dataclass
from enum import Enum, auto
from types import SimpleNamespace

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QMessageBox, QPushButton

from fman.impl.onboarding import tutorial as tutorial_module
from fman.impl.overlay import Overlay
from fman.impl.widgets import MessageBox


EXPECTED_URL = 'https://workflow-tools.com/fman-plus-plus/help/macos-setup'
SETUP_ALERT_TEXTS = ('macOS', 'extra configuration')
RESULT_TITLE = 'Intercepted browser request'
DEMO_TIMEOUT_SECONDS = 30
POLL_INTERVAL_MS = 100


@dataclass(frozen=True)
class StartMacOSSetupDemo:
	"""Start the real first-run tour and capture its setup prompt."""
	pass


MACOS_SETUP_STEPS = (StartMacOSSetupDemo,)


class _Stage(Enum):
	WELCOME = auto()
	SETUP_ALERT = auto()
	RESULT = auto()


class MacOSSetupDemo:
	"""Own the recording-only platform and browser fixture."""

	def __init__(self, window, client, screenshots, advance, fail,
			plugin_support, tutorial_factory):
		self._window = window
		self._client = client
		self._screenshots = screenshots
		self._advance = advance
		self._fail = fail
		self._plugin_support = plugin_support
		self._tutorial_factory = tutorial_factory
		self._original_predicate = None
		self._original_webbrowser = None
		self._calls = []
		self._stage = _Stage.WELCOME
		self._deadline = 0
		self._stopped = False
		self._timer = QTimer()
		self._timer.setInterval(POLL_INTERVAL_MS)
		self._timer.timeout.connect(self._on_timer)
		self._tutorial = None
		self._result_dialog = None
		self._seen_dialog = None
		app = QApplication.instance()
		if app is not None:
			app.aboutToQuit.connect(self.stop)

	def run(self, _step):
		self._guard(self._start)

	def _start(self):
		panes = self._plugin_support.get_panes()
		if not panes:
			raise RuntimeError('No pane for onboarding tutorial')
		self._original_predicate = tutorial_module._is_macos_catalina_or_later
		self._original_webbrowser = tutorial_module.webbrowser
		tutorial_module._is_macos_catalina_or_later = lambda: True
		# Replace only the tutorial's lookup; other code keeps its browser.
		tutorial_module.webbrowser = SimpleNamespace(open=self._intercept)
		self._tutorial = self._tutorial_factory(panes[0], is_first_run=True)
		self._tutorial.start()
		self._deadline = time.monotonic() + DEMO_TIMEOUT_SECONDS
		self._timer.start()

	def _intercept(self, url):
		self._calls.append(url)
		return True

	def _guard(self, action):
		"""Fail the recording instead of raising from a timer callback."""
		try:
			action()
		except Exception:
			logging.getLogger(__name__).exception('macOS setup demo failed')
			self._finish(self._fail)

	def _on_timer(self):
		self._guard(self._poll)

	def _poll(self):
		if time.monotonic() >= self._deadline:
			logging.getLogger(__name__).warning(
				'macOS setup demo timed out in stage %s', self._stage.name)
			self._finish(self._fail)
		elif self._stage is _Stage.WELCOME:
			self._capture_welcome()
		elif self._stage is _Stage.SETUP_ALERT:
			self._capture_setup_alert()
		elif self._has_settled(self._result_dialog):
			self._capture('macos-setup-browser-request')
			self._timer.stop()
			self._result_dialog.accept()

	def _capture_welcome(self):
		# The overlay is a child of the main window, not a top-level window.
		no_button = next((
			button for overlay in self._window.findChildren(Overlay)
			for button in overlay.findChildren(QPushButton)
			if button.text().replace('&', '') == 'No'
			and button.isVisible() and button.isEnabled()
		), None)
		if no_button is None:
			return
		self._capture('macos-setup-welcome')
		self._stage = _Stage.SETUP_ALERT
		# The click blocks until the alert closes. Qt does not fire a timer
		# again from inside its own callback, so click outside of it.
		QTimer.singleShot(
			0, lambda: self._guard(lambda: self._decline_tour(no_button)))

	def _decline_tour(self, no_button):
		if self._stopped:
			return
		no_button.click()
		# The tutorial's close handler has returned, so all requests are in.
		if not self._stopped:
			self._show_result()

	def _get_setup_alert(self):
		dialog = self._window.get_open_dialog()
		if isinstance(dialog, MessageBox) and \
			all(text in dialog.text() for text in SETUP_ALERT_TEXTS):
			return dialog
		return None

	def _capture_setup_alert(self):
		dialog = self._get_setup_alert()
		if dialog is None:
			return
		ok = dialog.button(QMessageBox.Ok)
		buttons = (ok, dialog.button(QMessageBox.Cancel))
		if not all(b and b.isVisible() and b.isEnabled() for b in buttons) or \
			not self._has_settled(dialog):
			return
		self._capture('macos-setup-prompt')
		self._timer.stop()
		ok.click()

	def _has_settled(self, dialog):
		"""Skip the first look: MessageBox wraps its text after showing."""
		if not dialog.isVisible():
			return False
		seen_before = self._seen_dialog is dialog
		self._seen_dialog = dialog
		return seen_before

	def _show_result(self):
		if self._calls != [EXPECTED_URL]:
			raise RuntimeError(
				'Unexpected browser requests: %r' % (self._calls,))
		dialog = MessageBox(self._window)
		dialog.setWindowTitle(RESULT_TITLE)
		# In-window dialogs have no title bar, so the text carries the label.
		dialog.setText(RESULT_TITLE + ':<br/>' + self._calls[0])
		dialog.setStandardButtons(QMessageBox.Ok)
		self._result_dialog = dialog
		self._stage = _Stage.RESULT
		self._timer.start()
		self._window.exec_dialog(dialog)
		self._result_dialog = None
		self._finish(self._advance)

	def _capture(self, name):
		self._client.send_screenshot(
			name, png=self._screenshots.screenshot_png())

	def _finish(self, then):
		if self._stopped:
			return
		self.stop()
		then()

	def stop(self):
		if self._stopped:
			return
		self._stopped = True
		self._timer.stop()
		dialog = self._result_dialog or self._get_setup_alert()
		self._result_dialog = self._seen_dialog = None
		if dialog is not None:
			dialog.reject()
		tutorial, self._tutorial = self._tutorial, None
		if tutorial is not None:
			try:
				tutorial.close_current_step()
			except Exception:
				# A half-started step must not keep the fixture installed.
				logging.getLogger(__name__).exception(
					'Could not close the tutorial step')
		if self._original_webbrowser is not None:
			tutorial_module._is_macos_catalina_or_later = \
				self._original_predicate
			tutorial_module.webbrowser = self._original_webbrowser
			self._original_predicate = self._original_webbrowser = None
