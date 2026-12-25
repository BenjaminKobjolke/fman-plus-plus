"""Keep fman usable when the context menu helper hangs or crashes."""

from fman.impl.system_context_menu.models import FailureStage, \
	MenuFailed, MenuRequest, MenuResult
from fman.impl.system_context_menu.process import HelperCommand, \
	HelperSession, get_helper_command
from PyQt5.QtCore import QObject, pyqtSignal
from time import monotonic
from typing import Callable, List, Optional, Set

_CRASH_MESSAGE = 'The Windows context menu crashed.'
_FAILURE_MESSAGE = 'The Windows context menu did not work this time.'
_ACTION_MESSAGE = 'A Windows action ended unexpectedly and may not have ' \
	'finished.'
_DISABLED_MESSAGE = ' fman does not show the Windows menu again until you ' \
	'restart fman.'
# For all helpers together, once after asking them and once after killing them.
_CLOSE_TIMEOUT_SECONDS = 1

class ContextMenuError(Exception):
	"""Names no files, captions or output, because it may be sent to fman."""
	def __init__(self, failure: MenuFailed) -> None:
		details = 'stage: ' + failure.stage.value
		if failure.timed_out:
			details += ', timed out'
		if failure.exit_code is not None:
			details += ', exit code: 0x%08X' % (failure.exit_code & 0xFFFFFFFF)
		super().__init__('The helper failed (%s)' % details)

class HelperSupervisor(QObject):
	"""Runs one helper per menu, and none after an extension crashed."""

	# There is something for report_failures() to tell.
	failed = pyqtSignal()

	def __init__(
		self, report_error: Callable[[str, Exception], None],
		get_command: Callable[[str], HelperCommand] = get_helper_command,
		parent: Optional[QObject] = None
	) -> None:
		super().__init__(parent)
		self._report_error = report_error
		self._get_command = get_command
		self._is_available = True
		self._known_failures: Set[MenuFailed] = set()
		self._unreported: List[MenuFailed] = []
	@property
	def is_available(self) -> bool:
		"""When False, only show fman's ordinary menu."""
		return self._is_available
	def show(
		self, request: MenuRequest, on_result: Callable[[MenuResult], None]
	) -> None:
		"""Calls on_result once, possibly before this method returns."""
		session = HelperSession(request, self._get_command, self)
		session.finished.connect(self._note)
		session.finished.connect(on_result)
		session.ended.connect(self._note)
		# Not earlier, because deleting a session kills its process.
		session.ended.connect(session.deleteLater)
		session.start()
	@property
	def active_action_count(self) -> int:
		"""How many Windows actions still run after their menu was closed."""
		return sum(session.has_active_action for session in self._sessions)
	def stop_actions(self) -> None:
		"""End their helpers, but not the programs that they started."""
		for session in self._sessions:
			if session.has_active_action:
				session.stop()
	def cancel_menus(self) -> None:
		"""End all helpers except those that run an action."""
		for session in self._sessions:
			if not session.has_active_action:
				session.stop()
	def close(self) -> None:
		"""End all helpers before fman quits. Blocks for a short time only."""
		sessions = self._sessions
		for session in sessions:
			session.stop()
		_wait_for_exit(sessions)
		for session in sessions:
			session.kill()
		_wait_for_exit(sessions)
	@property
	def _sessions(self) -> List[HelperSession]:
		return self.findChildren(HelperSession)
	def report_failures(self) -> None:
		"""Tell the user, once per kind of failure.

		Call this when no menu is open, because it may show a dialog.
		"""
		failures, self._unreported = self._unreported, []
		for failure in failures:
			self._report_error(
				_get_message(failure), ContextMenuError(failure)
			)
	def _note(self, result: Optional[MenuResult]) -> None:
		if not isinstance(result, MenuFailed):
			return
		if result.is_crash:
			self._is_available = False
		if result not in self._known_failures:
			self._known_failures.add(result)
			self._unreported.append(result)
			self.failed.emit()

def _get_message(failure: MenuFailed) -> str:
	if failure.stage == FailureStage.INVOCATION:
		result = _ACTION_MESSAGE
	else:
		result = _CRASH_MESSAGE if failure.is_crash else _FAILURE_MESSAGE
	return result + (_DISABLED_MESSAGE if failure.is_crash else '')

def _wait_for_exit(sessions: List[HelperSession]) -> None:
	deadline = monotonic() + _CLOSE_TIMEOUT_SECONDS
	for session in sessions:
		session.wait_for_exit(max(0, int(1000 * (deadline - monotonic()))))
