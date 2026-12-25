"""Show the Windows menu for a file view and run what the user chose."""

from fman.impl.system_context_menu.input_guard import InputGuard
from fman.impl.system_context_menu.models import ActionSelected, \
	MenuFailed, MenuRequest, MenuResult
from fman.impl.system_context_menu.presentation import MenuPresentation, \
	ProviderEntry, capture_source, create_presentation
from fman.impl.system_context_menu.recovery import HelperSupervisor
from functools import partial
from PyQt5 import sip
from PyQt5.QtCore import QEventLoop, QObject, QTimer
from PyQt5.QtGui import QContextMenuEvent
from PyQt5.QtWidgets import QApplication, QWidget
from typing import Callable, Hashable, Iterable, List, Optional, Tuple, \
	TYPE_CHECKING, Union

import ctypes
import os

if TYPE_CHECKING:
	from fman.impl.view import FileListView
	from fman.impl.widgets import MainWindow

_ACTIVATION_TIMEOUT_MS = 500
_REPORT_INTERVAL_MS = 500

Entries = Iterable[ProviderEntry]

def is_fman_in_front() -> bool:
	user32 = ctypes.windll.user32
	window = ctypes.c_void_p(user32.GetForegroundWindow())
	if not window:
		# Windows is just switching from one window to another.
		return True
	process_id = ctypes.c_ulong()
	user32.GetWindowThreadProcessId(window, ctypes.byref(process_id))
	return process_id.value == os.getpid()

class ContextMenuPresenter(QObject):
	def __init__(
		self, supervisor: HelperSupervisor, window: 'MainWindow',
		is_enabled: Callable[[], bool],
		is_in_front: Callable[[], bool] = is_fman_in_front
	) -> None:
		super().__init__(window)
		self._supervisor = supervisor
		self._window = window
		self._is_enabled = is_enabled
		self._is_in_front = is_in_front
		self._is_open = False
		# Failures can come at any time, but the message needs a quiet moment.
		self._report_timer = QTimer(self)
		self._report_timer.setInterval(_REPORT_INTERVAL_MS)
		self._report_timer.timeout.connect(self._report_when_idle)
		supervisor.failed.connect(lambda: self._report_timer.start())
	def present(
		self, entries: Entries, view: 'FileListView',
		event: QContextMenuEvent, clicked: Optional[str], y_offset: int
	) -> Union[Entries, Callable[[], Entries]]:
		"""The entries, or a function when the Windows menu can show them.

		The function shows that menu, runs the chosen action and returns the
		entries that fman's ordinary menu must show instead, normally none.
		"""
		if self._is_open:
			return ()
		if not self._is_enabled() or not self._supervisor.is_available:
			return entries
		presentation = create_presentation(
			entries, capture_source(view, event, clicked, y_offset)
		)
		if presentation.request is None:
			return presentation.entries
		return partial(self._show, view, presentation)
	def _show(
		self, view: 'FileListView', presentation: MenuPresentation
	) -> Entries:
		state = _get_state(view)
		self._is_open = True
		try:
			with InputGuard():
				result = self._wait_for_result(presentation.request)
				falls_back = isinstance(result, MenuFailed) \
					and result.allows_ordinary_menu and self._is_in_front()
				if falls_back or isinstance(result, ActionSelected):
					_activate(self._window)
		finally:
			self._is_open = False
		if sip.isdeleted(view) or _get_state(view) != state:
			# The action would run on other files than the menu was opened for.
			return ()
		if isinstance(result, ActionSelected):
			presentation.callback_for(result.action_id)()
		return presentation.entries if falls_back else ()
	def _wait_for_result(self, request: MenuRequest) -> Optional[MenuResult]:
		"""None when fman quits in the meantime."""
		results: List[MenuResult] = []
		loop = QEventLoop()
		def on_result(result: MenuResult) -> None:
			results.append(result)
			loop.quit()
		self._supervisor.show(request, on_result)
		if not results:
			loop.exec()
		return results[0] if results else None
	def _report_when_idle(self) -> None:
		if self._is_open or QApplication.activePopupWidget() \
			or QApplication.activeModalWidget() \
			or self._window.get_open_dialog():
			return
		self._report_timer.stop()
		self._supervisor.report_failures()

def _get_state(view: 'FileListView') -> Tuple[Hashable, ...]:
	return (
		view.model().get_location(), frozenset(view.get_selected_files()),
		view.get_file_under_cursor()
	)

def _activate(window: QWidget) -> None:
	"""Actions ask Qt which pane has the focus. Without the window, none has."""
	if window.isActiveWindow():
		return
	loop = QEventLoop()
	QApplication.instance().focusWindowChanged.connect(loop.quit)
	QTimer.singleShot(_ACTIVATION_TIMEOUT_MS, loop.quit)
	window.activateWindow()
	if not window.isActiveWindow():
		loop.exec()
