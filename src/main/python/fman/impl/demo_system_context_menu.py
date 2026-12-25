"""Record the Windows context menu: turned off, on, canceled and off again."""

from dataclasses import dataclass
from enum import Enum
from fman.impl.demo_scripts_system_context_menu import RecordWindowsMenu, \
	WindowsMenuStill as Still
from fman.impl.demo_system_context_menu_capture import WindowImage, \
	capture_menus
from fman.impl.demo_system_context_menu_windows import RecordedMenus, \
	Steps, TIMEOUT_SECONDS, wait_for
from fman.impl.util.qt.key_events import post_chord, post_context_menu
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QContextMenuEvent
from PyQt5.QtWidgets import QApplication, QMenu, QWidget
from time import monotonic
from typing import Callable, FrozenSet, Optional, Protocol, TypeVar, \
	TYPE_CHECKING

import logging

if TYPE_CHECKING:
	from automated_screenshot_connector import DemoClient
	from fman.impl.plugins import PluginSupport
	from fman.impl.scripting.automation import AutomationActions
	from fman.impl.system_context_menu.settings import \
		SystemContextMenuSetting

TOGGLE_COMMAND = 'toggle_windows_system_context_menu'
_INTERVAL_MS = 20
# Plugins show the selection a bit later, from threads.
_SETTLE_SECONDS = .5
_LOG = logging.getLogger(__name__)
_T = TypeVar('_T')

class RecordingProblem(Enum):
	UNSUPPORTED = 'this fman has no Windows context menu'
	ALREADY_ON = 'the Windows context menu was already on'
	SETTING_UNCHANGED = 'the command did not change the setting'
	FILES_MISSING = 'the pane does not show enough files'
	ORDINARY_MENU_MISSING = "fman's ordinary menu did not open"
	WINDOWS_MENU_FAILED = 'fman showed its ordinary menu instead'
	SELECTION_NOT_SHOWN = 'the clicked file is not the only selected one'
	SELECTION_NOT_RESTORED = 'the menu or its temporary selection stayed'
	FOCUS_NOT_RECOVERED = 'the keyboard does not control the file list again'

class RecordingError(Exception):
	def __init__(self, problem: RecordingProblem) -> None:
		super().__init__('%s: %s' % (problem.name, problem.value))

class FocusResult(Enum):
	RECOVERED = 'verified, the Down key moved the cursor'
	NOT_RECOVERED = 'the file list did not get it back'
	NO_FOREGROUND = 'NOT VERIFIED, no window has the foreground, as on a ' \
		'locked or hidden desktop'
	FOREIGN_FOREGROUND = 'NOT VERIFIED, another window has the foreground'

@dataclass(frozen=True)
class ListState:
	selected: FrozenSet[str]
	cursor: Optional[str]

class MenuDesktop(Protocol):
	def watch_menus(self) -> RecordedMenus:
		"""Call it before each opening."""
	def read_image(self, window: int) -> Optional[WindowImage]: ...
	def foreground_window(self) -> int:
		"""0 when there is none."""
	def press_down(self) -> None:
		"""Goes to whichever window has the foreground."""

def _create_desktop() -> MenuDesktop:
	from fman.impl.demo_system_context_menu_win32 import Win32MenuDesktop
	return Win32MenuDesktop()

class SystemContextMenuDemo:
	"""A timer continues the recording, because the menus run event loops."""
	def __init__(
		self, window: QWidget, client: 'DemoClient',
		screenshots: 'AutomationActions', advance: Callable[[], None],
		fail: Callable[[], None], plugin_support: 'PluginSupport',
		setting: Optional['SystemContextMenuSetting'],
		create_desktop: Callable[[], MenuDesktop] = _create_desktop
	) -> None:
		self._window = window
		self._client = client
		self._screenshots = screenshots
		self._advance = advance
		self._fail = fail
		self._plugin_support = plugin_support
		self._setting = setting
		self._create_desktop = create_desktop
		self._still = Still.OFF
		self._view = None
		self._turned_on = False
		self._timer = QTimer(window)
		self._timer.setInterval(_INTERVAL_MS)
		self._timer.timeout.connect(self._continue)
		QApplication.instance().aboutToQuit.connect(self.close)
	def run(self, _: RecordWindowsMenu) -> None:
		# The observations are evidence, like the stills.
		_LOG.setLevel(logging.INFO)
		self._steps = self._record()
		self._timer.start()
	def close(self) -> None:
		"""Stop, and close the menus that this recording opened."""
		self._timer.stop()
		if self._turned_on:
			self._turned_on = False
			try:
				if self._setting.is_enabled():
					# Also ends a helper that is still starting.
					self._setting.toggle()
			except Exception:
				_LOG.exception('Could not turn the Windows menu off.')
		menu = self._find_ordinary_menu()
		if menu:
			menu.close()
	def _continue(self) -> None:
		try:
			next(self._steps)
		except StopIteration:
			self.close()
			self._advance()
		except Exception as error:
			_LOG.exception(
				'Recording %s failed: %s', self._still.value, error
			)
			self.close()
			self._fail()
	def _record(self) -> Steps[None]:
		if self._setting is None:
			raise RecordingError(RecordingProblem.UNSUPPORTED)
		if self._setting.is_enabled():
			raise RecordingError(RecordingProblem.ALREADY_ON)
		self._desktop = self._create_desktop()
		yield from self._prepare_list()
		yield from self._record_ordinary_menu(Still.OFF)
		yield from self._toggle(True)
		obstacle = self._find_focus_obstacle()
		yield from self._record_native_menus()
		focus = obstacle or (yield from self._check_focus())
		_LOG.log(
			logging.INFO if focus is FocusResult.RECOVERED
			else logging.WARNING, 'Keyboard focus: %s', focus.value
		)
		yield from self._toggle(False)
		yield from self._record_ordinary_menu(Still.OFF_AGAIN)
		# Not earlier, because the other states are evidence nevertheless.
		if focus is FocusResult.NOT_RECOVERED:
			raise RecordingError(RecordingProblem.FOCUS_NOT_RECOVERED)
	def _prepare_list(self) -> Steps[None]:
		pane = self._plugin_support.get_active_pane() \
			or self._plugin_support.get_panes()[0]
		self._view = pane._widget.get_file_view()
		model = self._view.model()
		yield from self._wait_until(
			lambda: model.rowCount() >= 2, RecordingProblem.FILES_MISSING
		)
		self._window.activateWindow()
		self._view.setFocus()
		self._view.clearSelection()
		# A file, because folders come first. Down needs a row below it.
		self._view.setCurrentIndex(model.index(model.rowCount() - 2, 0))
	def _record_ordinary_menu(self, still: Still) -> Steps[None]:
		self._still = still
		before = self._open_menu()
		menu = yield from self._wait_for(
			self._find_ordinary_menu, RecordingProblem.ORDINARY_MENU_MISSING
		)
		self._check_clicked_file_is_selected()
		self._send_window(still)
		post_chord(menu, 'Escape')
		yield from self._wait_until_closed(before)
	def _record_native_menus(self) -> Steps[None]:
		menus = self._desktop.watch_menus()
		before = self._open_menu()
		popups = ()
		for still, open_next in (
			(Still.ROOT, lambda: menus.wait_for_root()),
			(Still.EXPANDED, lambda: menus.open_windows_menu(popups[-1])),
			(Still.NESTED, lambda: menus.open_nested_menu(popups[-1]))
		):
			self._still = still
			popups += (yield from self._unless_it_failed(open_next())),
			self._check_clicked_file_is_selected()
			capture = yield from capture_menus(
				menus, popups, self._desktop.read_image
			)
			_LOG.info('%s: %s, %s', still.value, menus.owner, capture.rects)
			self._client.send_screenshot(still.value, png=capture.png)
		self._still = Still.CANCELLED
		yield from menus.dismiss()
		yield from self._wait_until_closed(before)
		self._send_window(Still.CANCELLED)
	def _unless_it_failed(self, steps: Steps[_T]) -> Steps[_T]:
		while True:
			if self._find_ordinary_menu():
				raise RecordingError(RecordingProblem.WINDOWS_MENU_FAILED)
			try:
				next(steps)
			except StopIteration as stop:
				return stop.value
			yield
	def _check_focus(self) -> Steps[FocusResult]:
		"""Never activates fman's window, which would hide a failure."""
		self._still = Still.FOCUS_BEFORE
		try:
			yield from self._wait_until(
				self._has_focus, RecordingProblem.FOCUS_NOT_RECOVERED
			)
			self._send_window(Still.FOCUS_BEFORE)
			self._still = Still.FOCUS_AFTER
			index = self._view.currentIndex()
			below = self._view.model().url(
				index.sibling(index.row() + 1, index.column())
			)
			# Directly before the key, which goes to any other window as well.
			obstacle = self._find_focus_obstacle()
			if obstacle:
				return obstacle
			self._desktop.press_down()
			yield from self._wait_until(
				lambda: self._has_focus()
				and self._read_list() == ListState(frozenset(), below),
				RecordingProblem.FOCUS_NOT_RECOVERED
			)
		except RecordingError:
			obstacle = self._find_focus_obstacle()
			return obstacle if obstacle is FocusResult.NO_FOREGROUND \
				else FocusResult.NOT_RECOVERED
		self._send_window(Still.FOCUS_AFTER)
		return FocusResult.RECOVERED
	def _has_focus(self) -> bool:
		return self._find_focus_obstacle() is None \
			and QApplication.focusWidget() is self._view
	def _find_focus_obstacle(self) -> Optional[FocusResult]:
		foreground = self._desktop.foreground_window()
		if not foreground:
			return FocusResult.NO_FOREGROUND
		if foreground != int(self._window.winId()):
			return FocusResult.FOREIGN_FOREGROUND
		return None
	def _toggle(self, is_on: bool) -> Steps[None]:
		if is_on:
			self._turned_on = True
		self._plugin_support.run_application_command(TOGGLE_COMMAND)
		# fman runs commands in another thread.
		yield from self._wait_until(
			lambda: self._setting.is_enabled() == is_on,
			RecordingProblem.SETTING_UNCHANGED
		)
	def _open_menu(self) -> ListState:
		"""Like a right-click. Returns what the menu must leave behind."""
		before = self._read_list()
		post_context_menu(self._view, QContextMenuEvent.Mouse)
		return before
	def _find_ordinary_menu(self) -> Optional[QMenu]:
		popup = QApplication.activePopupWidget()
		is_ours = isinstance(popup, QMenu) and popup.parent() is self._view
		return popup if is_ours else None
	def _check_clicked_file_is_selected(self) -> None:
		state = self._read_list()
		_LOG.info('%s: menu open, %s', self._still.value, state)
		if state.selected != {state.cursor}:
			raise RecordingError(RecordingProblem.SELECTION_NOT_SHOWN)
	def _wait_until_closed(self, before: ListState) -> Steps[None]:
		yield from self._wait_until(
			lambda: not self._find_ordinary_menu()
			and self._read_list() == before,
			RecordingProblem.SELECTION_NOT_RESTORED
		)
		settled = monotonic() + _SETTLE_SECONDS
		yield from self._wait_until(
			lambda: monotonic() >= settled,
			RecordingProblem.SELECTION_NOT_RESTORED
		)
		_LOG.info('%s: menu closed, %s', self._still.value, before)
	def _read_list(self) -> ListState:
		return ListState(
			frozenset(self._view.get_selected_files()),
			self._view.get_file_under_cursor()
		)
	def _send_window(self, still: Still) -> None:
		self._client.send_screenshot(
			still.value, png=self._screenshots.screenshot_png()
		)
	def _wait_until(
		self, condition: Callable[[], bool], problem: RecordingProblem
	) -> Steps[None]:
		yield from self._wait_for(lambda: condition() or None, problem)
	def _wait_for(
		self, find: Callable[[], Optional[_T]], problem: RecordingProblem
	) -> Steps[_T]:
		return (yield from wait_for(
			find, lambda: RecordingError(problem), TIMEOUT_SECONDS
		))
