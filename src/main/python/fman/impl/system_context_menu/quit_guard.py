"""Ask before fman quits while a Windows action still runs."""

from fman.impl.single_instance import bring_to_front
from fman.impl.system_context_menu.active_actions import ActiveActions
from PyQt5.QtCore import QEvent, QObject, QTimer
from PyQt5.QtWidgets import QApplication, QWidget
from typing import Callable

class QuitGuard(QObject):
	"""Every way to quit closes the main window first."""
	def __init__(
		self, window: QWidget, active_actions: ActiveActions,
		quit_: Callable[[], None]
	) -> None:
		super().__init__(window)
		self._window = window
		self._active_actions = active_actions
		self._quit = quit_
		self._is_asking = False
		window.installEventFilter(self)
	def eventFilter(self, watched: QObject, event: QEvent) -> bool:
		if event.type() != QEvent.Close \
			or not self._active_actions.is_any_running \
			or QApplication.instance().isSavingSession():
			return False
		event.ignore()
		if not self._is_asking:
			self._is_asking = True
			# Not now: while Qt closes a window, it lets a second attempt pass.
			QTimer.singleShot(0, self._ask)
		return True
	def _ask(self) -> None:
		try:
			# It may be minimized or hidden in the tray.
			bring_to_front(self._window)
			may_quit = self._active_actions.confirm_quit()
		finally:
			self._is_asking = False
		if may_quit:
			self._quit()
