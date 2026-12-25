"""The recording of the Windows context menu; this suite owns a QApplication.

The file view, the presenter and the setting are real. The helper, its menus
and the desktop are stand-ins.
"""

from automated_screenshot_connector import DemoClient, DemoScript
from automated_screenshot_connector.steps import CustomStep
from fbs_runtime.platform import is_windows
from fman.impl import demo_system_context_menu
from fman.impl.demo import DemoPlayer
from fman.impl.demo_scripts_system_context_menu import RecordWindowsMenu, \
	WindowsMenuStill as Still
from fman.impl.demo_system_context_menu import FocusResult, MenuDesktop, \
	RecordingProblem, SystemContextMenuDemo
from fman.impl.demo_system_context_menu_capture import WindowImage
from fman.impl.demo_system_context_menu_windows import MenuKey, \
	MenuObservation, RecordedMenus
from fman.impl.plugins import PluginSupport
from fman.impl.scripting.automation import AutomationActions
from fman.impl.system_context_menu.models import FailureStage, \
	MenuCancelled, MenuFailed
from fman.impl.system_context_menu.presenter import ContextMenuPresenter
from fman.impl.system_context_menu.settings import \
	SystemContextMenuSetting
from fman.impl.util.qt.key_events import post_chord
from fman.impl.util.settings import Settings
from fman_unittest.impl.system_context_menu.view_case import LOCATION, \
	StubSupervisor, ViewCase
from fman_unittest.impl.test_demo_system_context_menu import FMAN, NESTED, \
	NOTE, FakeWindows
from os.path import join
from PyQt5.QtCore import QRect, QTimer
from PyQt5.QtGui import QColor, QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import MagicMock, patch

import socket

TIMEOUT_SECONDS = .5
# The last file with another one below it.
CURSOR, NEXT = LOCATION + '/b', LOCATION + '/folder'
OPEN_MENU = b'ordinary menu'
NATIVE = [Still.ROOT, Still.EXPANDED, Still.NESTED]
FOREIGN_WINDOW = -1


class HelperStandIn(StubSupervisor):
	"""Its menus open and close later, like those of a process."""
	def __init__(self, windows):
		super().__init__()
		self._windows = windows
		self._on_result = None
		self.opens = True
		self.on_closed = lambda: None
		self._timer = QTimer(self)
		self._timer.timeout.connect(self._answer_when_closed)
		self._timer.start(1)

	def show(self, request, on_result):
		self.requests.append(request)
		self._on_result = on_result
		self._was_open = False
		if self.opens:
			QTimer.singleShot(5, self._windows.show)

	def cancel_menus(self):
		self._windows.open.clear()
		self._windows.identities.clear()
		self._answer()

	def _answer_when_closed(self):
		if self._on_result and self._was_open and not self._windows.open:
			self._answer()
		self._was_open = bool(self._windows.open)

	def _answer(self):
		on_result, self._on_result = self._on_result, None
		if on_result:
			self.on_closed()
			on_result(MenuCancelled())

	@property
	def is_waiting(self):
		return self._on_result is not None


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class RecordingCase(ViewCase):
	def setUp(self):
		super().setUp()
		self.windows = FakeWindows()
		self.supervisor = HelperStandIn(self.windows)
		self.settings = Settings(
			join(self.enterContext(TemporaryDirectory()), 'Settings.json')
		)
		self.setting = SystemContextMenuSetting(
			self.settings, self.supervisor.cancel_menus
		)
		self.presenter = ContextMenuPresenter(
			self.supervisor, self.window, self.setting.is_enabled,
			lambda: True
		)
		self.client = MagicMock(spec=DemoClient)
		self.screenshots = MagicMock(spec=AutomationActions)
		self.screenshots.screenshot_png.side_effect = self._describe
		self.plugin_support = MagicMock(spec=PluginSupport)
		self.plugin_support.get_active_pane.return_value = SimpleNamespace(
			_widget=SimpleNamespace(get_file_view=lambda: self.view)
		)
		self.plugin_support.run_application_command.side_effect = self._toggle
		self.foreground = int(self.window.winId())
		self.desktop = MagicMock(spec=MenuDesktop)
		self.desktop.watch_menus.side_effect = \
			lambda: RecordedMenus(self.windows, FMAN, TIMEOUT_SECONDS)
		self.desktop.read_image.side_effect = _paint
		self.desktop.foreground_window.side_effect = lambda: self.foreground
		self.desktop.press_down.side_effect = self._press_down
		self.enterContext(patch.object(
			demo_system_context_menu, 'TIMEOUT_SECONDS', TIMEOUT_SECONDS
		))
		self.enterContext(
			patch.object(demo_system_context_menu, '_SETTLE_SECONDS', 0)
		)
		self.advance, self.fail_ = MagicMock(), MagicMock()
		self.demo = self._create_demo(self.setting)

	def _create_demo(self, setting):
		demo = SystemContextMenuDemo(
			self.window, self.client, self.screenshots, self.advance,
			self.fail_, self.plugin_support, setting, lambda: self.desktop
		)
		self.addCleanup(demo.close)
		return demo

	def _describe(self):
		if QApplication.activePopupWidget():
			return OPEN_MENU
		return self.view.get_file_under_cursor().encode()

	def _toggle(self, name):
		self.assertEqual('toggle_windows_system_context_menu', name)
		# fman runs commands in another thread.
		QTimer.singleShot(5, self.setting.toggle)

	def _press_down(self):
		self.view.place_cursor_at(NEXT)

	def _record(self):
		self.demo.run(RecordWindowsMenu())
		self._wait_until(lambda: self.advance.called or self.fail_.called)

	def _wait_until(self, condition):
		deadline = monotonic() + 20
		while not condition():
			self.assertLess(monotonic(), deadline)
			QTest.qWait(1)

	def _record_failure(self, problem):
		with self.assertLogs(demo_system_context_menu.__name__) as logs:
			self._record()
		self.fail_.assert_called_once_with()
		self.advance.assert_not_called()
		self.assertIn(problem.value, logs.output[-1])
		self._assert_cleaned_up()

	def _assert_cleaned_up(self):
		self.assertFalse(self.setting.is_enabled())
		self.assertFalse(self.supervisor.is_waiting)
		self.assertEqual([], self.windows.open)
		self.assertIsNone(QApplication.activePopupWidget())
		self.assertEqual([], self.view.get_selected_files())
		self.assertEqual([], self.calls)

	def _get_stills(self):
		return [
			call.args[0] for call in self.client.send_screenshot.mock_calls
		]

	def _assert_stills(self, stills):
		self.assertEqual([still.value for still in stills], self._get_stills())


class SequenceTest(RecordingCase):
	def test_all_states(self):
		self._record()
		self.fail_.assert_not_called()
		self.advance.assert_called_once_with()
		self._assert_stills(Still)
		pngs = {
			Still(call.args[0]): call.kwargs['png']
			for call in self.client.send_screenshot.mock_calls
		}
		for still in NATIVE:
			self.assertFalse(QImage.fromData(pngs.pop(still), 'PNG').isNull())
		self.assertEqual({
			Still.OFF: OPEN_MENU,
			Still.CANCELLED: CURSOR.encode(),
			Still.FOCUS_BEFORE: CURSOR.encode(),
			Still.FOCUS_AFTER: NEXT.encode(),
			Still.OFF_AGAIN: OPEN_MENU
		}, pngs)
		self.assertEqual(1, len(self.supervisor.requests))
		self._assert_cleaned_up()

	def test_menu_is_navigated_with_native_keys_only(self):
		with patch.object(
			demo_system_context_menu, 'post_chord', wraps=post_chord
		) as post:
			self._record()
		# They close the two ordinary menus.
		self.assertEqual(
			['Escape'] * 2, [call.args[1] for call in post.mock_calls]
		)
		self.assertEqual(
			set(MenuKey), {key for _, key in self.windows.keys}
		)

	def test_step_names_the_stills(self):
		self.assertEqual((
			'windows-menu-off', 'windows-menu-root', 'windows-menu-expanded',
			'windows-menu-nested', 'windows-menu-cancelled',
			'windows-menu-focus-before', 'windows-menu-focus-after',
			'windows-menu-off-again'
		), RecordWindowsMenu().stills)

	def test_does_not_start_with_the_setting_on(self):
		self.setting.toggle()
		with self.assertLogs(demo_system_context_menu.__name__) as logs:
			self._record()
		self.fail_.assert_called_once_with()
		self.assertIn(RecordingProblem.ALREADY_ON.value, logs.output[-1])
		# It is not the recording's to change.
		self.assertTrue(self.setting.is_enabled())
		self._assert_stills([])

	def test_platform_without_the_menu(self):
		self.demo = self._create_demo(None)
		self._record_failure(RecordingProblem.UNSUPPORTED)

	def test_no_ordinary_menu(self):
		self.enterContext(
			patch.object(self.view, '_get_context_menu', return_value=())
		)
		self._record_failure(RecordingProblem.ORDINARY_MENU_MISSING)

	def test_command_without_effect(self):
		self.plugin_support.run_application_command.side_effect = None
		self._record_failure(RecordingProblem.SETTING_UNCHANGED)

	def test_selection_that_stays(self):
		def keep_selection():
			self.view.select([LOCATION + '/a'])
		self.supervisor.on_closed = keep_selection
		with patch.object(self.view, 'clearSelection'):
			with self.assertLogs(demo_system_context_menu.__name__) as logs:
				self._record()
		self.fail_.assert_called_once_with()
		self.assertIn(
			RecordingProblem.SELECTION_NOT_RESTORED.value, logs.output[-1]
		)


	@patch.object(demo_system_context_menu, '_SETTLE_SECONDS', .2)
	def test_waits_for_plugins_that_show_the_selection(self):
		shown = []
		def on_closed():
			QTimer.singleShot(50, lambda: shown.append('nothing selected'))
		self.supervisor.on_closed = on_closed
		at_still = {}
		def send(name, png):
			at_still[name] = list(shown)
		self.client.send_screenshot.side_effect = send
		self._record()
		self.assertEqual(
			['nothing selected'], at_still[Still.CANCELLED.value]
		)


class FocusTest(RecordingCase):
	def test_unavailable_focus_is_not_a_pass(self):
		self._record_without_verified_focus(0, FocusResult.NO_FOREGROUND)

	def test_foreign_foreground_is_not_a_pass(self):
		self._record_without_verified_focus(
			FOREIGN_WINDOW, FocusResult.FOREIGN_FOREGROUND
		)

	def _record_without_verified_focus(
		self, foreground: int, expected: FocusResult
	) -> None:
		self.foreground = foreground
		# After logging the focus result, Qt must still toggle the setting
		# and open and dismiss the final ordinary menu.
		with patch.object(demo_system_context_menu, 'TIMEOUT_SECONDS', 2):
			with self.assertLogs(demo_system_context_menu.__name__, 'WARNING') as logs:
				self._record()
		messages = '\n'.join(logs.output)
		self.assertFalse(self.fail_.called, messages)
		self.assertIn(expected.value, messages)
		self.advance.assert_called_once_with()
		self.desktop.press_down.assert_not_called()
		self._assert_stills([Still.OFF, *NATIVE, Still.CANCELLED, Still.OFF_AGAIN])
		self._assert_cleaned_up()

	def test_desktop_that_was_locked_meanwhile(self):
		self._change_foreground_on_close(0)
		self._record()
		self.advance.assert_called_once_with()
		self.desktop.press_down.assert_not_called()
		self.assertNotIn(Still.FOCUS_AFTER.value, self._get_stills())

	def test_focus_that_does_not_return(self):
		self._change_foreground_on_close(FOREIGN_WINDOW)
		self._record_failure(RecordingProblem.FOCUS_NOT_RECOVERED)
		self.desktop.press_down.assert_not_called()
		self._assert_stills([
			Still.OFF, *NATIVE, Still.CANCELLED, Still.OFF_AGAIN
		])

	def test_key_without_effect(self):
		self.desktop.press_down.side_effect = None
		self._record_failure(RecordingProblem.FOCUS_NOT_RECOVERED)
		self.desktop.press_down.assert_called_once_with()
		self.assertNotIn(Still.FOCUS_AFTER.value, self._get_stills())

	def test_no_key_when_another_window_comes_to_the_front(self):
		def describe():
			if Still.CANCELLED.value in self._get_stills():
				self.foreground = FOREIGN_WINDOW
			return b'png'
		self.screenshots.screenshot_png.side_effect = describe
		self._record()
		self.advance.assert_called_once_with()
		self.desktop.press_down.assert_not_called()
		self.assertIn(Still.FOCUS_BEFORE.value, self._get_stills())
		self.assertNotIn(Still.FOCUS_AFTER.value, self._get_stills())

	def _change_foreground_on_close(self, foreground):
		def change():
			self.foreground = foreground
		self.supervisor.on_closed = change


class CleanupTest(RecordingCase):
	def test_missing_nested_menu_keeps_the_earlier_stills(self):
		self.windows.menus[NESTED] = self.windows.menus[NOTE]
		self._record_failure(MenuObservation.NESTED_MENU_MISSING)
		self._assert_stills([Still.OFF, Still.ROOT, Still.EXPANDED])

	def test_helper_that_is_still_starting(self):
		self.supervisor.opens = False
		self._record_failure(MenuObservation.OWNER_MISSING)

	def test_helper_that_fails(self):
		def fail(_, on_result):
			on_result(MenuFailed(FailureStage.STARTUP))
		self.supervisor.show = fail
		self._record_failure(RecordingProblem.WINDOWS_MENU_FAILED)

	def test_recorder_that_raises(self):
		error = OSError('no recorder')
		self.client.send_screenshot.side_effect = [None, error]
		with self.assertLogs(demo_system_context_menu.__name__, 'ERROR'):
			self._record()
		self.fail_.assert_called_once_with()
		self._assert_cleaned_up()

	def test_disconnected_recorder(self):
		server = self.enterContext(socket.create_server(('127.0.0.1', 0)))
		self.client = DemoClient(server.getsockname()[1])
		connection, _ = server.accept()
		connection.close()
		self.demo = self._create_demo(self.setting)
		with self.assertLogs('automated_screenshot_connector', 'ERROR'):
			self._record()
		self.advance.assert_called_once_with()
		self._assert_cleaned_up()

	def test_quit_while_the_menu_is_open(self):
		self._quit_when(lambda: len(self.windows.open) == 2)

	def test_quit_while_the_ordinary_menu_is_open(self):
		self._quit_when(QApplication.activePopupWidget)

	def _quit_when(self, condition):
		self.demo.run(RecordWindowsMenu())
		def close():
			if condition():
				timer.stop()
				# As when the recording failed and fman then quits.
				self.demo.close()
				self.demo.close()
		timer = QTimer()
		timer.timeout.connect(close)
		timer.start(1)
		self._wait_until(lambda: not timer.isActive())
		self._wait_until(lambda: not self.view.get_selected_files())
		QTest.qWait(50)
		self._assert_cleaned_up()
		self.advance.assert_not_called()
		self.fail_.assert_not_called()


class PlayerTest(RecordingCase):
	def setUp(self):
		super().setUp()
		self.player = DemoPlayer(
			self.window, self.client, DemoScript(id=99, name='test', steps=()),
			1, self.screenshots, self.plugin_support,
			system_context_menu_setting=self.setting
		)
		patcher = patch.object(QApplication, 'instance')
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_records_with_the_setting_of_fman(self):
		with patch.object(
			demo_system_context_menu, 'SystemContextMenuDemo', autospec=True
		) as demo:
			step = RecordWindowsMenu()
			self.player._execute(CustomStep(step))
		self.assertIs(self.setting, demo.call_args.args[-1])
		demo.return_value.run.assert_called_once_with(step)
		for end in self.player._fail, self.player._finish:
			demo.return_value.close.reset_mock()
			end()
			demo.return_value.close.assert_called_once_with()


def _paint(window):
	image = QImage(40, 30, QImage.Format_RGB32)
	image.fill(QColor('white'))
	image.setPixelColor(5, 5, QColor('red'))
	return WindowImage(QRect(window * 40, 0, 40, 30), image)
