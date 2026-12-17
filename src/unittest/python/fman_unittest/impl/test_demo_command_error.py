"""Tests for the focused command-error recording sequence."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox, QWidget
from automated_screenshot_connector.steps import (
	Command, CustomStep, Pause, flatten,
)

from fman.impl.demo_command_error import (
	CaptureCommandErrorState, CommandErrorDemo, CommandErrorState,
)
from fman.impl.demo_scripts import get_script
from fman.impl.ui_command_error_names import (
	COMMAND_PALETTE_TEXT, RECORDING_DEMO_ID, RECORDING_DEMO_NAME,
	RECORDING_ERROR_MARKER,
	RECORDING_STILL_DIALOG, RECORDING_STILL_DISMISSED,
	RECORDING_STILL_SEND_FOCUSED, RECORDING_STILL_SENT,
)
from fman.localization_keys import ERROR_REPORT_SEND, ERROR_REPORT_SENT
import fman


class CommandErrorDemoTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.window = QWidget()
		self.window.show()
		self.window.activateWindow()
		self.app.processEvents()
		self.addCleanup(self.window.close)
		self.client = MagicMock()
		self.screenshots = MagicMock()
		self.screenshots.screenshot_png.return_value = b'png'
		self.advance = MagicMock()
		self.fail = MagicMock()
		self.demo = CommandErrorDemo(
			self.window, self.client, self.screenshots,
			self.advance, self.fail,
		)

	def _dialog(self, text, send_button=True):
		dialog = QMessageBox(self.window)
		# Showing a QMessageBox (or sending it a QShowEvent) under a native window
		# crashes Qt's offscreen platform: embed it unshown and fake visibility.
		dialog.setWindowFlags(Qt.Widget)
		dialog.setText(text)
		if send_button:
			dialog.setStandardButtons(QMessageBox.Apply)
			button = dialog.button(QMessageBox.Apply)
			button.setText(fman.translate(ERROR_REPORT_SEND))
			button.isVisible = lambda: True
			self.addCleanup(lambda: button)  # keeps the patched wrapper alive
		dialog.isVisible = lambda: True
		self.addCleanup(dialog.deleteLater)
		self.app.processEvents()
		return dialog

	def test_ignores_absent_or_unrelated_error_dialogs(self):
		self.assertIsNone(self.demo._find_fixture_dialog())
		self._dialog('A different plugin error', send_button=True)
		self.assertIsNone(self.demo._find_fixture_dialog())

	def test_rejects_fixture_dialog_without_the_real_send_report_button(self):
		self._dialog(RECORDING_ERROR_MARKER, send_button=False)
		self.assertIsNone(self.demo._find_fixture_dialog())

	def test_rejects_fixture_dialog_with_a_differently_labeled_button(self):
		dialog = self._dialog(RECORDING_ERROR_MARKER)
		dialog.button(QMessageBox.Apply).setText('Submit')
		self.assertIsNone(self.demo._find_fixture_dialog())

	def test_focuses_the_real_send_report_button(self):
		dialog = self._dialog(RECORDING_ERROR_MARKER)
		match = self.demo._find_fixture_dialog()
		self.assertIsNotNone(match)
		self.assertGreaterEqual(match[0].width(), 1100)
		self.demo._focus_send_report(*match)
		self.app.processEvents()
		self.assertIs(dialog.button(QMessageBox.Apply), QApplication.focusWidget())

	def test_captures_only_the_actual_success_status(self):
		self.window.get_status_snapshot = MagicMock(return_value=SimpleNamespace(
			active=True, current_text='still working',
		))
		self.demo.capture(CommandErrorState.SENT, 'sent')
		self.demo._check()
		self.client.send_screenshot.assert_not_called()

		self.window.get_status_snapshot.return_value = SimpleNamespace(
			active=True, current_text=fman.translate(ERROR_REPORT_SENT),
		)
		with patch('fman.impl.demo_command_error.QTimer.singleShot'):
			self.demo._check()

		self.client.send_screenshot.assert_called_once_with('sent', png=b'png')
		self.advance.assert_called_once_with()
		self.fail.assert_not_called()

	def test_demo_60_is_registered_with_the_four_real_capture_states(self):
		script = get_script(RECORDING_DEMO_ID, [])
		self.assertEqual(RECORDING_DEMO_NAME, script.name)
		self.assertEqual(
			[
				(CommandErrorState.DIALOG, RECORDING_STILL_DIALOG),
				(CommandErrorState.DISMISSED, RECORDING_STILL_DISMISSED),
				(CommandErrorState.SEND_FOCUSED, RECORDING_STILL_SEND_FOCUSED),
				(CommandErrorState.SENT, RECORDING_STILL_SENT),
			],
			[
				(action.step.state, action.step.still_name)
				for _, action in flatten(script.steps)
				if isinstance(action, CustomStep)
				and isinstance(action.step, CaptureCommandErrorState)
			],
		)
		self.assertEqual(RECORDING_DEMO_ID, script.id)
		for action_index, action in enumerate(script.steps):
			if isinstance(action, CaptureCommandErrorState):
				self.assertIsInstance(script.steps[action_index + 1], Pause)
				self.assertGreaterEqual(
					script.steps[action_index + 1].seconds, 1.0)
		self.assertIsInstance(script.steps[-1], Pause)
		self.assertGreaterEqual(script.steps[-1].seconds, 6.0)
		for action_index, action in enumerate(script.steps):
			if isinstance(action, Command) and \
					action.line == COMMAND_PALETTE_TEXT:
				self.assertGreaterEqual(
					script.steps[action_index - 1].seconds, 1.6)

	def test_missing_dialog_times_out_instead_of_fabricating_a_capture(self):
		self.demo.capture(CommandErrorState.DIALOG, 'dialog', timeout_s=0)
		with patch('fman.impl.demo_command_error.time.monotonic', return_value=1):
			self.demo._check()

		self.client.send_screenshot.assert_not_called()
		self.fail.assert_called_once_with()

