"""Regression tests for the macOS first-run setup recording (demo 65)."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from PyQt5.QtCore import QEventLoop, QObject, QTimer, pyqtSignal
from PyQt5.QtWidgets import QApplication, QDialog, QPushButton, QWidget
from automated_screenshot_connector import DemoClient
from automated_screenshot_connector.steps import (
	CustomStep, DemoScript, flatten,
)

from fman import CANCEL, OK
from fman.impl.demo import DemoPlayer
from fman.impl.demo_macos_setup import MacOSSetupDemo, StartMacOSSetupDemo
from fman.impl.demo_scripts import get_script
from fman.impl.onboarding import tutorial as tutorial_module
from fman.impl.onboarding.tutorial import Tutorial
from fman.impl.overlay import Overlay
from fman.impl.scripting.automation import AutomationActions
from fman.impl.widgets import MainWindow, MessageBox

DEMO_ID = 65
SETUP_URL = 'https://workflow-tools.com/fman-plus-plus/help/macos-setup'
WELCOME = 'macos-setup-welcome'
PROMPT = 'macos-setup-prompt'
REQUEST = 'macos-setup-browser-request'
SETUP_TEXT = 'On macOS, fman++ requires extra configuration.'
SAFETY_TIMEOUT_MS = 10000
# Each clock read takes this long: the third poll exceeds the 30 s limit, after
# the demo had one look at the setup alert.
EXPIRING_CLOCK_STEP_SECS = 12


class _PaneWidget(QObject):
	location_changed = pyqtSignal(object)


class MacOSSetupDemoTest(TestCase):
	"""Plays the real tutorial, overlay and alert in a real main window."""

	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		# QMessageBox.showEvent needs a native window menu, which the offscreen
		# platform lacks; QDialog's keeps the rest of the lifecycle real.
		def show_event(box, event):
			QDialog.showEvent(box, event)
			box.shown.emit()
		self._patch(patch.object(MessageBox, 'showEvent', show_event))
		self.window = MainWindow(self.app, [], None, None, None, None)
		self.window.resize(800, 600)
		self.window.show()
		self.addCleanup(self.app.processEvents)
		self.addCleanup(self.window.close)
		self._patch(patch('fman._get_ui', return_value=self.window))
		self.real_open = self._patch(patch('webbrowser.open'))
		self.original_webbrowser = tutorial_module.webbrowser
		self.original_predicate = tutorial_module._is_macos_catalina_or_later
		self.clock_step = 0
		self.now = 0
		self._patch(patch(
			'fman.impl.demo_macos_setup.time',
			SimpleNamespace(monotonic=self._monotonic)))
		self.stills = []
		self.dialog_texts = []
		self.failing_still = None
		self.events = []
		self.loop = QEventLoop()
		self.metrics = MagicMock()
		self.plugin_support = MagicMock()
		self.plugin_support.get_panes.return_value = [
			SimpleNamespace(_widget=_PaneWidget())]
		client = MagicMock(spec=DemoClient)
		client.send_screenshot.side_effect = self._record_still
		screenshots = MagicMock(spec=AutomationActions)
		screenshots.screenshot_png.return_value = b'png'
		self.demo = MacOSSetupDemo(
			self.window, client, screenshots,
			lambda: self._end('advance'), lambda: self._end('fail'),
			self.plugin_support, self._tutorial,
		)
		self.addCleanup(self.demo.stop)

	def test_ok_requests_the_dedicated_address_once(self):
		self._play()
		self.assertEqual(['advance'], self.events)
		self.assertEqual([WELCOME, PROMPT, REQUEST], self.stills)
		self.assertIn('extra configuration', self.dialog_texts[1])
		self.assertIn(SETUP_URL, self.dialog_texts[2])
		self._assert_cleaned_up()

	def test_dialogs_are_captured_only_after_their_queued_layout(self):
		# MessageBox finishes wrapping its text in a timer queued by showEvent;
		# a poll that is already due can run before it and capture clipped text.
		layouts = []
		self.window.before_dialog.connect(lambda dialog: dialog.shown.connect(
			lambda: QTimer.singleShot(0, lambda: layouts.append(dialog.text()))))
		real_exec = self.window.exec_dialog

		def exec_dialog(dialog):
			QTimer.singleShot(0, self.demo._on_timer)
			return real_exec(dialog)
		self.on_still = layouts.append
		with patch.object(self.window, 'exec_dialog', exec_dialog):
			self._play()
		self.assertEqual(['advance'], self.events)
		self.assertEqual(
			[WELCOME, self.dialog_texts[1], PROMPT, self.dialog_texts[2], REQUEST],
			layouts)

	def test_hidden_or_disabled_no_button_times_out(self):
		for hide in (
			lambda overlay: overlay.hide(),
			lambda overlay: overlay.findChildren(QPushButton)[0].setEnabled(False),
		):
			with self.subTest():
				self.setUp()
				self.clock_step = EXPIRING_CLOCK_STEP_SECS
				self._run()
				hide(self.window.findChildren(Overlay)[0])
				self._wait()
				self._assert_failed_after([])

	def test_unrelated_alert_times_out_and_is_left_alone(self):
		self.clock_step = EXPIRING_CLOCK_STEP_SECS
		left_open = []
		self.on_fail = lambda: (
			left_open.append(self.window.get_open_dialog().isVisible()),
			self.window.get_open_dialog().reject())
		with self._on_close(lambda: self.window.show_alert('Unrelated')):
			self._play()
		self.assertEqual([True], left_open)
		self._assert_failed_after([WELCOME])

	def test_setup_alert_without_cancel_times_out_and_is_dismissed(self):
		self.clock_step = EXPIRING_CLOCK_STEP_SECS
		with self._on_close(lambda: self.window.show_alert(SETUP_TEXT)):
			self._play()
		self._assert_failed_after([WELCOME])

	def test_deadline_before_the_first_look_at_the_alert_dismisses_it(self):
		self.clock_step = 16
		self._play()
		self._assert_failed_after([WELCOME])

	def test_wrong_missing_or_duplicate_requests_fail_without_confirmation(self):
		for urls in (
			(), ('https://workflow-tools.com/fman-plus-plus/help/',),
			(SETUP_URL, SETUP_URL),
		):
			def on_close():
				self.window.show_alert(SETUP_TEXT, OK | CANCEL)
				for url in urls:
					tutorial_module.webbrowser.open(url)
			with self.subTest(urls=urls):
				self.setUp()
				with self._on_close(on_close):
					with self.assertLogs('fman.impl.demo_macos_setup', 'ERROR'):
						self._play()
				self._assert_failed_after([WELCOME, PROMPT])

	def test_screenshot_error_at_every_stage_fails_cleanly(self):
		names = [WELCOME, PROMPT, REQUEST]
		for index, name in enumerate(names):
			with self.subTest(name=name):
				self.setUp()
				self.failing_still = name
				with self.assertLogs('fman.impl.demo_macos_setup', 'ERROR'):
					self._play()
				self._assert_failed_after(names[:index])

	def test_result_display_error_fails_cleanly(self):
		real_exec = self.window.exec_dialog

		def exec_dialog(dialog):
			if SETUP_URL in dialog.text():
				raise RuntimeError('display')
			return real_exec(dialog)
		with patch.object(self.window, 'exec_dialog', exec_dialog):
			with self.assertLogs('fman.impl.demo_macos_setup', 'ERROR'):
				self._play()
		self._assert_failed_after([WELCOME, PROMPT])

	def test_startup_errors_fail_cleanly(self):
		def no_panes():
			self.plugin_support.get_panes.return_value = []

		def no_factory():
			self.demo._tutorial_factory = None

		def start_error():
			# Fails after the step was set but before its signal was connected.
			self.command_error = RuntimeError('start')
		for break_startup in (no_panes, no_factory, start_error):
			with self.subTest(break_startup.__name__):
				self.setUp()
				break_startup()
				with self.assertLogs('fman.impl.demo_macos_setup', 'ERROR'):
					self._play()
				self._assert_failed_after([])

	def test_stop_before_the_scheduled_click_never_clicks(self):
		self._run()
		self.demo._on_timer()
		self.assertEqual([WELCOME], self.stills)
		self.demo.stop()
		self.demo.stop()
		self.app.processEvents()
		self.assertEqual([], self.events)
		self.assertNotIn('AbortedTour', [
			call.args[0] for call in self.metrics.track.call_args_list])
		self._assert_cleaned_up()

	def test_stop_dismisses_an_open_confirmation_without_advancing(self):
		# What application shutdown does through aboutToQuit.
		real_exec = self.window.exec_dialog

		def exec_dialog(dialog):
			if SETUP_URL in dialog.text():
				QTimer.singleShot(0, self.demo.stop)
				QTimer.singleShot(0, self.loop.quit)
			return real_exec(dialog)
		with patch.object(self.window, 'exec_dialog', exec_dialog):
			self._play()
		self.assertEqual([], self.events)
		self.assertEqual([WELCOME, PROMPT], self.stills)
		self._assert_cleaned_up()

	def test_stop_before_run_is_safe(self):
		self.demo.stop()
		self._assert_cleaned_up()

	def _patch(self, patcher):
		self.addCleanup(patcher.stop)
		return patcher.start()

	def _monotonic(self):
		self.now += self.clock_step
		return self.now

	def _on_close(self, on_close):
		return patch.object(Tutorial, 'on_close', lambda _: on_close())

	def _tutorial(self, pane, is_first_run):
		callback = MagicMock()
		callback.add_listener.side_effect = getattr(self, 'command_error', None)
		return Tutorial(
			is_first_run, self.window, pane, self.app, callback, self.metrics)

	def _record_still(self, name, png):
		self.assertEqual(b'png', png)
		if name == self.failing_still:
			raise OSError('screenshot transport')
		dialog = self.window.get_open_dialog()
		self.dialog_texts.append(dialog.text() if dialog else None)
		self.stills.append(name)
		getattr(self, 'on_still', lambda _: None)(name)

	def _end(self, event):
		self.events.append(event)
		if event == 'fail':
			getattr(self, 'on_fail', lambda: None)()
		self.loop.quit()

	def _run(self):
		self.demo.run(StartMacOSSetupDemo())

	def _wait(self):
		if not self.events:
			timer = QTimer()
			timer.setSingleShot(True)
			timer.timeout.connect(self.loop.quit)
			timer.start(SAFETY_TIMEOUT_MS)
			self.loop.exec()
			self.assertTrue(timer.isActive(), 'Demo did not end')
		self.app.processEvents()

	def _play(self):
		self._run()
		self._wait()

	def _assert_failed_after(self, stills):
		self.assertEqual(['fail'], self.events)
		self.assertEqual(stills, self.stills)
		self._assert_cleaned_up()

	def _assert_cleaned_up(self):
		self.assertIsNone(self.window.get_open_dialog())
		self.assertEqual([], [
			widget for widget in self.window.findChildren((Overlay, MessageBox))
			if widget.isVisible()
		])
		self.assertIs(self.original_webbrowser, tutorial_module.webbrowser)
		self.assertIs(
			self.original_predicate, tutorial_module._is_macos_catalina_or_later)
		self.assertFalse(self.demo._timer.isActive())
		self.real_open.assert_not_called()


class MacOSSetupDemoRegistrationTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_demo_is_registered_for_stills_only(self):
		root = Path(__file__).resolve().parents[5]
		config = json.loads(
			(root / 'tools/create_media/fman.json').read_text(encoding='utf-8'))
		entry = next(
			item for item in config['demos'] if item['id'] == DEMO_ID)
		script = get_script(DEMO_ID, [])
		self.assertEqual('visual-macos-first-run-setup', script.name)
		self.assertEqual(script.name, entry['name'])
		self.assertEqual([], entry['formats'])
		self.assertEqual((1920, 1080), (entry['width'], entry['height']))
		self.assertEqual([StartMacOSSetupDemo()], [
			action.step for _, action in flatten(script.steps)
			if isinstance(action, CustomStep)
		])

	def test_player_delegates_and_stops_the_demo_at_every_end(self):
		step = StartMacOSSetupDemo()
		for end in ('_fail', '_finish'):
			with self.subTest(end):
				window = QWidget()
				self.addCleanup(window.close)
				player = DemoPlayer(
					window, MagicMock(spec=DemoClient),
					DemoScript(id=DEMO_ID, name='test', steps=()), 1, MagicMock(),
					plugin_support=MagicMock(), tutorial_factory=MagicMock(),
				)
				with patch('fman.impl.demo.MacOSSetupDemo', autospec=True) as demo:
					with patch.object(player, '_advance') as advance:
						player._execute(CustomStep(step))
				demo.return_value.run.assert_called_once_with(step)
				# The demo advances the script itself; a second one skips a step.
				advance.assert_not_called()
				with patch(
					'fman.impl.demo.QApplication.instance', return_value=None,
				):
					getattr(player, end)()
				demo.return_value.stop.assert_called_once_with()
