"""Focused recording of the first-run macOS setup prompt."""

import time
from dataclasses import dataclass

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QMessageBox

from fman.impl.onboarding import tutorial as tutorial_module
from fman.impl.widgets import MessageBox


EXPECTED_URL = 'https://workflow-tools.com/fman-plus-plus/help/macos-setup'
@dataclass(frozen=True)
class StartMacOSSetupDemo:
	"""Start the real first-run tour and capture its setup prompt."""
	pass


MACOS_SETUP_STEPS = (StartMacOSSetupDemo,)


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
		self._original_browser = None
		self._calls = []
		self._stage = 0
		self._deadline = 0
		self._timer = QTimer()
		self._timer.setInterval(100)
		self._timer.timeout.connect(self._poll)
		self._tutorial = None
		self._result_dialog = None
		app = QApplication.instance()
		if app is not None:
			app.aboutToQuit.connect(self.stop)

	def run(self, _step):
		try:
			panes = self._plugin_support.get_panes()
			if not panes:
				raise RuntimeError('No pane for onboarding tutorial')
			self._original_predicate = tutorial_module._is_macos_catalina_or_later
			self._original_browser = tutorial_module.webbrowser
			self._calls = []
			tutorial_module._is_macos_catalina_or_later = lambda: True
			class Browser:
				@staticmethod
				def open(url):
					self._calls.append(url)
					return True
			self._original_open = tutorial_module.webbrowser.open
			tutorial_module.webbrowser.open = Browser.open
			self._tutorial = self._tutorial_factory(panes[0], is_first_run=True)
			self._tutorial.start()
			self._deadline = time.monotonic() + 30
			self._stage = 1
			self._timer.start()
		except Exception:
			self.stop()
			self._fail()

	def _poll(self):
		dialog = self._window.get_open_dialog()
		if self._stage == 1:
			# The tutorial's No button follows its normal close hook, which opens
			# the actual setup dialog. The overlay owns that button.
			for widget in QApplication.topLevelWidgets():
				if widget.isVisible() and widget.__class__.__name__ == 'Overlay':
					buttons = widget.findChildren(__import__('PyQt5.QtWidgets',
						fromlist=['QPushButton']).QPushButton)
					no_button = next((
						b for b in buttons
						if b.text().replace('&', '') == 'No'
					), None)
					if no_button is not None:
						self._client.send_screenshot('macos-setup-welcome',
							png=self._screenshots.screenshot_png())
						self._stage = 2
						QTimer.singleShot(0, no_button.click)
						return
		elif self._stage == 2 and isinstance(dialog, MessageBox) and dialog.isVisible():
			text = dialog.text().lower()
			if 'additional configuration' in text or 'macos' in text:
				self._client.send_screenshot('macos-setup-prompt',
					png=self._screenshots.screenshot_png())
				ok = dialog.button(QMessageBox.Ok)
				if ok is None or not ok.isEnabled():
					return self._timeout()
				self._stage = 3
				ok.click()
				QTimer.singleShot(100, self._show_result)
				return
		elif time.monotonic() >= self._deadline:
			self._timeout()

	def _show_result(self):
		if self._calls != [EXPECTED_URL]:
			self._timeout()
			return
		self._result_dialog = MessageBox(
			'Browser launch intercepted. Requested URL: ' + self._calls[0],
			QMessageBox.Ok, QMessageBox.Ok, self._window,
		)
		self._result_dialog.setWindowTitle('Intercepted browser request')
		self._result_dialog.show()
		self._client.send_screenshot('macos-setup-browser-request',
			png=self._screenshots.screenshot_png())
		self._result_dialog.accept()
		self.stop()
		self._advance()

	def _timeout(self):
		self.stop()
		self._fail()

	def stop(self):
		self._timer.stop()
		if self._original_predicate is not None:
			tutorial_module._is_macos_catalina_or_later = self._original_predicate
			tutorial_module.webbrowser.open = self._original_open
			self._original_predicate = None
			self._original_open = None
