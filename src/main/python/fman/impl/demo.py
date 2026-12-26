"""Demo playback for the automated-application-screenshots recording tool.

fman opts into that tool's contract (see the tool repo's
docs/AUTOMATION_INTERFACE.md): in demo mode it plays a scripted sequence of UI
actions and reports demo_started/screenshot/demo_ended events over a socket so
the tool can record a GIF/MP4 plus PNG stills. fman renders ``Screenshot``
stills itself with Qt and uploads them inline. Video frames are captured from
the screen. A plain ``ScreenStill`` asks the tool to capture the explicitly
identified current window; special child, terminal and Explorer targets keep
their own handles. The tool tries ``PrintWindow`` and can fall back to the
corresponding screen region. Looking up a destroyed or stale native handle can
yield a zero-sized rectangle, which does not by itself identify a failure in
the desktop session.

The reusable step model, socket client and CLI parser come from the stdlib-only
core of the ``automated_screenshot_connector`` library (installed via
the ``demos`` group in pyproject.toml). The library also ships a Qt player, but it
hard-imports PySide6 while fman is a PyQt5 app, so ``DemoPlayer`` below is a
PyQt5 port of the library's ``KeyEventDemoPlayer``: it posts real key events to
the focused widget, which also reaches fman's modal Quicksearch dialog (command
palette / inline filter) since QTimers keep firing inside nested modal loops.

The scripts it plays live in ``demo_scripts.py``.
"""

from dataclasses import dataclass
import json
import logging
import os
import subprocess
import sys
import time

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtGui import QContextMenuEvent
from PyQt5.QtWidgets import QAbstractItemView, QApplication, QMenu, QMessageBox
from fman.impl.util.qt.key_events import (
	parse_chord, post_chord, post_context_menu, post_text,
)
from fman.impl.demo_window import foreground_process_window
from fman.impl.demo_context_menu import (
	OpenContextMenuSubmenu, choose_context_menu_action, open_context_menu_submenu,
)
from fman.impl.demo_drop import DropCursorFile, drop_cursor_file
from fman.impl.demo_unpainted_window import (
	CloseUnpaintedWindow, ShowUnpaintedWindow, close_unpainted_window,
	show_unpainted_window,
)
from fman.impl.demo_environment import set_demo_environment_value
from fman.impl.demo_command_error import (
	CaptureCommandErrorState, CommandErrorDemo,
)
from fman.impl.demo_file_mention_limit import FileMentionLimitDemo
from fman.impl.demo_file_mention_steps import FILE_MENTION_STEPS
from fman.impl.demo_goto_network import NetworkGoToDemo
from fman.impl.demo_goto_network_steps import NETWORK_DEMO_STEPS
from fman.impl.demo_textviewer_tail import ObserveTailDemo, TailDemoPhase
from fman.impl.demo_typing_delay import CaptureWhileWaiting, capture_while_waiting
from fman.impl.demo_macos_setup import MacOSSetupDemo, MACOS_SETUP_STEPS

from automated_screenshot_connector.steps import (
	CustomStep, InsertChar, PressReturn, SendKey, SendScreenshot, flatten,
)

from fman.impl.demo_native_dialogs import (
	close_native_dialogs, raise_native_dialogs,
)
from fman.impl.demo_terminal_windows import (
	CloseNewTerminalWindows, RaiseNewTerminalWindows,
	RememberTerminalWindows, TerminalWindows,
)

# Let the window finish its first paint before the demo starts typing.
START_DELAY_MS = 500
# Hold the final state briefly so the recording doesn't end abruptly.
END_HOLD_MS = 1000
TERMINAL_STEPS = (
	RememberTerminalWindows, RaiseNewTerminalWindows, CloseNewTerminalWindows,
)

@dataclass(frozen=True)
class OpenContextMenu:
	"""Open the file context menu for the cursor's row, like the Menu key."""


@dataclass(frozen=True)
class ChooseContextMenuAction:
	"""Trigger a named action from the currently open file context menu."""

	text: str


@dataclass(frozen=True)
class ScreenStill:
	"""Ask the recording tool to capture a still from the screen or a window.

	Separate windows such as the progress window are included in screen captures.
	"""
	name: str
	terminal_window: bool = False
	explorer_window: bool = False


@dataclass(frozen=True)
class RaiseExplorerWindow:
	"""Raise the Explorer window opened by the mapped-drive demo."""

	title_part: str


@dataclass(frozen=True)
class OpenExplorerWindow:
	"""Open an Explorer window for a demo folder."""

	path: str


@dataclass(frozen=True)
class CloseNativeDialogs:
	"""Close this process's native shell dialogs and return focus to the file list."""


@dataclass(frozen=True)
class RaiseNativeDialogs:
	"""Lift this process's shell dialogs above the topmost demo window \
	so the recorder captures them."""


@dataclass(frozen=True)
class LaunchFman:
	"""Launch another fman process with arguments relative to the active pane."""

	args: tuple[str, ...]


@dataclass(frozen=True)
class ExpectChildWindow:
	"""Find the new fman window showing the folder and try to bring it
	to the foreground.
	"""

	folder: str
	timeout_s: float = 20.0


@dataclass(frozen=True)
class ExpectForwarded:
	"""Wait for a normal launch to forward to this demo's active pane."""

	folder: str
	timeout_s: float = 20.0


@dataclass(frozen=True)
class AddNewConsoleDefault:
	"""Add the updated nested default after a demo has loaded its settings."""

	settings_file: str


@dataclass(frozen=True)
class ShowSavedSettings:
	"""Show values read back from the isolated profile after a demo save."""


@dataclass(frozen=True)
class ChangeDemoEnvironmentValue:
	"""Change the demo environment value to the seeded second folder."""


@dataclass(frozen=True)
class WaitForOverwriteQuestion:
	"""Capture and answer the overwrite question, failing if it never opens."""

	timeout_s: float = 30.0


@dataclass(frozen=True)
class OpenPluginInfoDialog:
	"""Open a Core plugin description without blocking the demo player."""

	title: str
	markdown: str


@dataclass(frozen=True)
class ClosePluginInfoDialog:
	"""Close the dialog opened by OpenPluginInfoDialog."""


class DemoPlayer(QObject):
	"""Plays one DemoScript by posting key events, then quits the app.

	Everything runs off single-shot QTimers so the event loop never blocks and
	the UI paints exactly as it would for human input.
	"""

	def __init__(self, window, client, script, hwnd, screenshots, plugin_support,
			tutorial_factory=None, system_context_menu_setting=None,
			command_callback=None):
		super().__init__(window)
		self._window = window
		self._client = client
		self._script = script
		self._hwnd = hwnd
		self._child_window_hwnd = None
		self._screenshots = screenshots
		self._plugin_support = plugin_support
		self._tutorial_factory = tutorial_factory
		self._system_context_menu_setting = system_context_menu_setting
		self._command_callback = command_callback
		self._manual_sync_demo = None
		self._plugin_info_dialog = None
		self._command_error_demo = None
		self._file_mention_demo = None
		self._network_goto_demo = None
		self._macos_setup_demo = None
		self._tail_demo = None
		self._locked_delete_demo = None
		self._system_context_menu_demo = None
		self._terminal_windows = TerminalWindows()
		self._explorer_window_hwnd = None
		self._unpainted_hwnd = None
		self._children = []
		self._actions = flatten(script.steps)
		self._index = 0
		self._check_chords()

	def _check_chords(self):
		"""Reject an unparsable chord now, not minutes into a recording."""
		for _, action in self._actions:
			if isinstance(action, SendKey):
				self._parse_chord(action.chord)

	def start(self):
		QTimer.singleShot(START_DELAY_MS, self._begin)

	def _begin(self):
		self._client.send_started(self._script.id, self._hwnd)
		self._advance()

	def _advance(self):
		if self._index >= len(self._actions):
			self._finish()
			return
		delay, action = self._actions[self._index]
		self._index += 1
		QTimer.singleShot(delay, lambda: self._execute(action))

	def _execute(self, action):
		if isinstance(action, InsertChar):
			self._send_char(action.char)
		elif isinstance(action, PressReturn):
			self._send_chord('Return')
		elif isinstance(action, SendKey):
			self._send_chord(action.chord)
		elif isinstance(action, SendScreenshot):
			self._client.send_screenshot(
				action.name, png=self._screenshots.screenshot_png())
		elif isinstance(action, CustomStep):
			if not self._run_custom_step(action.step):
				return
		self._advance()

	def _run_custom_step(self, step):
		"""Run `step`. Return False when it advances or fails the script itself."""
		for step_types, run in self._self_advancing_steps():
			if isinstance(step, step_types):
				run(step)
				return False
		for step_types, run in self._immediate_steps():
			if isinstance(step, step_types):
				# Only a step that failed the script returns False.
				return run(step) is not False
		# Other custom steps remain ignored; a Wait's delay already elapsed.
		return True

	def _self_advancing_steps(self):
		from fman.impl.demo_scripts_locked_delete import RunLockedDeleteDemo
		from fman.impl.demo_scripts_manual_sync import MANUAL_SYNC_STEPS
		from fman.impl.demo_scripts_system_context_menu import (
			RecordWindowsMenu,
		)

		return (
			(MANUAL_SYNC_STEPS, self._run_manual_sync_step),
			(RunLockedDeleteDemo, self._run_locked_delete_step),
			(RecordWindowsMenu, self._run_system_context_menu_step),
			(NETWORK_DEMO_STEPS, self._run_network_goto_step),
			(MACOS_SETUP_STEPS, self._run_macos_setup_step),
			(FILE_MENTION_STEPS, self._run_file_mention_step),
			(CaptureCommandErrorState, self._capture_command_error_state),
			(TailDemoPhase, self._run_tail_demo_step),
			(WaitForOverwriteQuestion, self._wait_for_overwrite_question),
			(CloseNativeDialogs, lambda _: self._close_native_dialogs()),
			(ExpectChildWindow, self._expect_child_window),
			(ExpectForwarded, self._expect_forwarded),
		)

	def _run_manual_sync_step(self, step):
		from fman.impl.demo_manual_sync import ManualSyncDemo

		if self._manual_sync_demo is None:
			self._manual_sync_demo = ManualSyncDemo(
				self._window, self._client, self._screenshots, self._advance,
				self._fail, self._plugin_support, self._command_callback,
			)
		self._manual_sync_demo.run(step)

	def _run_locked_delete_step(self, step):
		from fman.impl.demo_locked_delete import LockedDeleteDemo

		if self._locked_delete_demo is None:
			self._locked_delete_demo = LockedDeleteDemo(
				self._window, self._client, self._screenshots,
				self._advance, self._fail, self._plugin_support,
			)
		self._locked_delete_demo.run(step)

	def _run_system_context_menu_step(self, step):
		from fman.impl.demo_system_context_menu import SystemContextMenuDemo

		if self._system_context_menu_demo is None:
			self._system_context_menu_demo = SystemContextMenuDemo(
				self._window, self._client, self._screenshots,
				self._advance, self._fail, self._plugin_support,
				self._system_context_menu_setting,
			)
		self._system_context_menu_demo.run(step)

	def _immediate_steps(self):
		return (
			(OpenContextMenu, lambda _: self._open_context_menu()),
			((ChooseContextMenuAction, OpenContextMenuSubmenu),
				self._context_menu_step),
			(TERMINAL_STEPS, self._terminal_step),
			(DropCursorFile,
				lambda step: drop_cursor_file(self._plugin_support, step)),
			(ScreenStill, self._send_screen_still),
			(CaptureWhileWaiting, self._capture_while_waiting),
			(ShowUnpaintedWindow, self._show_unpainted_window),
			(CloseUnpaintedWindow, lambda _: self._close_unpainted_window()),
			(RaiseNativeDialogs, lambda _: raise_native_dialogs()),
			(RaiseExplorerWindow, self._raise_explorer_window),
			(OpenExplorerWindow,
				lambda step: subprocess.Popen(['explorer.exe', step.path])),
			(LaunchFman, self._launch_fman),
			(AddNewConsoleDefault, self._add_new_console_default),
			(ShowSavedSettings, lambda _: self._show_saved_settings()),
			(ChangeDemoEnvironmentValue,
				lambda _: self._change_demo_environment_value()),
			(OpenPluginInfoDialog, self._open_plugin_info_dialog),
			(ClosePluginInfoDialog, lambda _: self._close_plugin_info_dialog()),
		)

	def _capture_while_waiting(self, step: CaptureWhileWaiting) -> bool:
		captured = capture_while_waiting(
			step, self._target(), self._client, self._screenshots,
		)
		if not captured:
			self._fail()
		return captured

	def _send_screen_still(self, step):
		if step.terminal_window:
			hwnd = self._terminal_windows.first_new_handle()
		elif step.explorer_window:
			hwnd = self._explorer_window_hwnd
		else:
			hwnd = self._child_window_hwnd
		if hwnd is None:
			hwnd = int(self._window.winId())
		self._client.send_screenshot(step.name, hwnd=hwnd)

	def _show_unpainted_window(self, step):
		self._unpainted_hwnd = show_unpainted_window(self._hwnd)
		if self._unpainted_hwnd is None:
			self._fail()
			return False
		self._client.send_screenshot(step.name, hwnd=self._unpainted_hwnd)
		return True

	def _run_file_mention_step(self, step):
		if self._file_mention_demo is None:
			self._file_mention_demo = FileMentionLimitDemo(
				self._window, self._client, self._screenshots,
				self._advance, self._fail, self._plugin_support,
			)
		self._file_mention_demo.run(step)

	def _run_network_goto_step(self, step):
		if self._network_goto_demo is None:
			self._network_goto_demo = NetworkGoToDemo(
				self._window, self._client, self._screenshots,
				self._advance, self._fail, self._plugin_support,
			)
		self._network_goto_demo.run(step)

	def _run_macos_setup_step(self, step):
		if self._macos_setup_demo is None:
			self._macos_setup_demo = MacOSSetupDemo(
				self._window, self._client, self._screenshots,
				self._advance, self._fail, self._plugin_support,
				self._tutorial_factory,
			)
		self._macos_setup_demo.run(step)

	def _capture_command_error_state(self, step):
		if self._command_error_demo is None:
			self._command_error_demo = CommandErrorDemo(
				self._window, self._client, self._screenshots,
				self._advance, self._fail,
			)
		self._command_error_demo.capture(
			step.state, step.still_name, step.timeout_s,
		)

	def _run_tail_demo_step(self, step):
		if self._tail_demo is None:
			self._tail_demo = ObserveTailDemo(
				self._window, self._client, self._screenshots,
				self._advance, self._fail, self._plugin_support,
			)
		self._tail_demo.run(step)

	def _open_plugin_info_dialog(self, step):
		from core.plugin_info_dialog import _PluginInfoDialog

		pane = self._window.get_panes()[0]
		font_pts = pane.get_file_view().font().pointSizeF()
		self._plugin_info_dialog = _PluginInfoDialog(
			step.title, step.markdown, font_pts, self._window,
		)
		self._plugin_info_dialog.show()

	def _close_plugin_info_dialog(self):
		if self._plugin_info_dialog is not None:
			self._plugin_info_dialog.close()
			self._plugin_info_dialog = None

	def _context_menu_step(
		self, step: ChooseContextMenuAction | OpenContextMenuSubmenu
	) -> bool:
		try:
			if isinstance(step, OpenContextMenuSubmenu):
				open_context_menu_submenu(step.text)
			else:
				choose_context_menu_action(step.text)
		except ValueError as error:
			logging.getLogger(__name__).error('%s', error)
			self._fail()
			return False
		return True

	def _raise_explorer_window(self, step):
		from fman.impl.demo_terminal_windows import (
			win32con, win32gui, win32process,
		)

		if win32con is None or win32gui is None or win32process is None:
			logging.getLogger(__name__).error(
				'Cannot raise the mapped-drive Explorer window because pywin32 '
				'is unavailable.'
			)
			self._fail()
			return False

		windows = []

		def collect(hwnd, _):
			if (
				win32gui.IsWindowVisible(hwnd)
				and win32gui.GetClassName(hwnd) in ('CabinetWClass', 'ExploreWClass')
				and step.title_part.casefold()
				in win32gui.GetWindowText(hwnd).casefold()
			):
				windows.append(hwnd)

		win32gui.EnumWindows(collect, None)
		if not windows:
			logging.getLogger(__name__).error(
				'No Explorer window appeared for %r.', step.title_part,
			)
			self._fail()
			return False

		self._explorer_window_hwnd = int(windows[0])
		flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE
		for hwnd in windows:
			win32gui.SetWindowPos(
				hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags,
			)
		_, process_id = win32process.GetWindowThreadProcessId(
			self._explorer_window_hwnd,
		)
		foreground_hwnd = foreground_process_window(
			process_id, step.title_part,
		)
		if foreground_hwnd is None:
			logging.getLogger(__name__).error(
				'Could not foreground the mapped-drive Explorer window.'
			)
			self._fail()
			return False
		self._explorer_window_hwnd = foreground_hwnd
		logging.getLogger(__name__).info(
			'Raised %d Explorer window(s) for %r.', len(windows),
			step.title_part,
		)
		return True

	def _add_new_console_default(self, step):
		settings_path = os.path.join(os.getcwd(), step.settings_file)
		with open(settings_path, 'r') as settings_file:
			settings = json.load(settings_file)
		settings.setdefault('native_file_manager', {})['new_console'] = True
		with open(settings_path, 'w') as settings_file:
			json.dump(settings, settings_file, indent=2)
			settings_file.write('\n')

	def _show_saved_settings(self):
		settings_path = os.path.join(
			os.environ['FMAN_DATA_DIRECTORY'], 'Plugins', 'User', 'Settings',
			'Core Settings (Windows).json',
		)
		with open(settings_path, 'r') as settings_file:
			settings = json.load(settings_file)
		base_path = os.path.join(
			os.getcwd(), 'src', 'main', 'resources', 'base', 'Plugins', 'Core',
			'Core Settings (Windows).json',
		)
		with open(base_path, 'r') as base_file:
			defaults = json.load(base_file)
		new_console = settings.get('native_file_manager', {}).get(
			'new_console',
			defaults['native_file_manager'].get('new_console', False),
		)
		font_size = settings['pane_font_size']
		self._settings_dialog = QMessageBox(self._window)
		self._settings_dialog.setWindowTitle('Saved Core settings')
		self._settings_dialog.setText(
			'pane_font_size: %s\nnative_file_manager.new_console: %s'
			% (font_size, str(new_console).lower())
		)
		self._settings_dialog.setStandardButtons(QMessageBox.NoButton)
		self._settings_dialog.open()

	def _change_demo_environment_value(self):
		set_demo_environment_value(os.environ['DEMO41_SECOND_FOLDER'])

	def _terminal_step(self, step):
		if isinstance(step, RememberTerminalWindows):
			self._terminal_windows.remember()
		elif isinstance(step, RaiseNewTerminalWindows):
			if self._terminal_windows.raise_new() == 0:
				logging.getLogger(__name__).error(
					'No new terminal window appeared. The command window may not '
					'have opened, or Windows Terminal may have reused an existing '
					'window.'
				)
				self._fail()
				return False
		elif isinstance(step, CloseNewTerminalWindows):
			self._terminal_windows.close_new()
		return True

	def _close_native_dialogs(self):
		close_native_dialogs()

		def restore_focus():
			self._window.activateWindow()
			pane = self._plugin_support.get_active_pane()
			if pane is None:
				focus_widget = self._window.focusWidget()
				panes = self._plugin_support.get_panes()
				pane = next((
					candidate for candidate in panes
					if focus_widget is not None and (
						focus_widget is candidate._widget
						or candidate._widget.isAncestorOf(focus_widget)
					)
				), panes[0] if panes else None)
			if pane is not None:
				pane._widget._view_mode.visible_view().setFocus()
			self._advance()

		QTimer.singleShot(500, restore_focus)

	def _wait_for_overwrite_question(self, step):
		from fman.impl.overwrite_dialog import OverwriteDialog
		from fman.impl.progress_dialog import ProgressDialog

		deadline = time.monotonic() + step.timeout_s

		def check():
			dialogs = self._window.findChildren(OverwriteDialog)
			dialog = next(
				(dialog for dialog in dialogs if dialog.isVisible()), None
			)
			progress_is_visible = any(
				window.isVisible()
				for window in self._window.findChildren(ProgressDialog)
			)
			if dialog is not None and not progress_is_visible:
				self._client.send_screenshot('ftp-overwrite-question')

				def answer():
					post_chord(dialog, 'Return')
					self._advance()

				# ScreenStill is captured on the tool's next screen frame.
				QTimer.singleShot(1000, answer)
			elif time.monotonic() >= deadline:
				self._fail()
			else:
				QTimer.singleShot(100, check)

		check()

	def _launch_fman(self, step):
		base_path = self._plugin_support.get_panes()[0].get_path()
		args = [
			arg if arg.startswith('--') else os.path.join(base_path, arg)
			for arg in step.args
		]
		self._children.append(subprocess.Popen([
			sys.executable, os.path.abspath(sys.argv[0]), *args,
		]))

	def _expect_child_window(self, step):
		deadline = time.monotonic() + step.timeout_s

		def check():
			child = self._children[-1] if self._children else None
			window_hwnd = (
				foreground_process_window(child.pid, step.folder)
				if child is not None and child.poll() is None else None
			)
			if (
				child is not None and window_hwnd is not None
			):
				self._child_window_hwnd = window_hwnd
				logging.getLogger(__name__).info(
					'Foreground child window HWND %s from PID %s for folder %r.',
					window_hwnd, child.pid, step.folder,
				)
				self._advance()
			elif time.monotonic() >= deadline:
				if child is None:
					logging.getLogger(__name__).warning(
						'Timed out waiting for child window (no child).'
					)
				else:
					logging.getLogger(__name__).warning(
						'Timed out waiting for child window from PID %s '
						'(exit code: %s).', child.pid, child.poll(),
					)
				self._fail()
			else:
				QTimer.singleShot(100, check)

		check()

	def _expect_forwarded(self, step):
		deadline = time.monotonic() + step.timeout_s

		def check():
			recent_child = self._children[-1] if self._children else None
			active_pane = self._plugin_support.get_active_pane()
			if (
				recent_child is not None
				and recent_child.poll() == 0
				and active_pane is not None
				and active_pane.get_path().endswith(step.folder)
				and all(child.poll() is None for child in self._children[:-1])
			):
				self._advance()
			elif time.monotonic() >= deadline:
				self._fail()
			else:
				QTimer.singleShot(100, check)

		check()

	def _close_unpainted_window(self):
		if self._unpainted_hwnd is not None:
			close_unpainted_window(self._unpainted_hwnd)
			self._unpainted_hwnd = None

	def _terminate_children(self):
		for child in self._children:
			if child.poll() is None:
				child.terminate()

	def _close_demos(self):
		if self._manual_sync_demo is not None:
			self._manual_sync_demo.close()
		if self._file_mention_demo is not None:
			self._file_mention_demo.stop()
		if self._network_goto_demo is not None:
			self._network_goto_demo.stop()
		if self._macos_setup_demo is not None:
			self._macos_setup_demo.stop()
		if self._tail_demo is not None:
			self._tail_demo.close()
		if self._locked_delete_demo is not None:
			self._locked_delete_demo.close()
		if self._system_context_menu_demo is not None:
			self._system_context_menu_demo.close()

	def _fail(self):
		"""Close a failed recording instead of raising from a timer callback."""
		self._close_demos()
		self._close_unpainted_window()
		self._terminal_windows.close_new()
		self._terminate_children()
		self._client.close()
		instance = QApplication.instance()
		if instance is not None:
			instance.quit()

	def _target(self):
		popup = QApplication.activePopupWidget()
		if isinstance(popup, QMenu):
			# The file view keeps focus while a menu is open, so Escape must target
			# the menu.
			return popup
		return QApplication.focusWidget() or self._window

	def _open_context_menu(self):
		view = QApplication.focusWidget()
		if not isinstance(view, QAbstractItemView):
			raise ValueError('OpenContextMenu needs a focused file view')
		# Right-button selection swallows Mouse; a posted Menu key bypasses
		# Qt's context-menu path.
		post_context_menu(view, QContextMenuEvent.Keyboard)

	def _send_char(self, ch):
		post_text(self._target(), ch)

	def _parse_chord(self, chord):
		return parse_chord(chord)

	def _send_chord(self, chord):
		post_chord(self._target(), chord)

	def _finish(self):
		self._close_demos()
		self._terminal_windows.close_new()
		self._terminate_children()
		self._client.send_ended(self._script.id)
		self._client.close()
		instance = QApplication.instance()
		if instance is not None:
			QTimer.singleShot(END_HOLD_MS, instance.quit)
