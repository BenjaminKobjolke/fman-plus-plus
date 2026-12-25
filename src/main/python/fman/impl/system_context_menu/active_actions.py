"""Ask the user about Windows actions that still run after their menu closed."""

from fman import APP_NAME, NO, YES
from fman.impl.system_context_menu.recovery import HelperSupervisor
from typing import Callable

_NONE_RUNNING = 'No Windows action is running.'
_CANNOT_UNDO = 'Stopping does not undo what was already done, and files may ' \
	'be left incomplete. Programs that were started stay open.'

class ActiveActions:
	def __init__(
		self, supervisor: HelperSupervisor, show_alert: Callable[..., int]
	) -> None:
		self._supervisor = supervisor
		self._show_alert = show_alert
	@property
	def is_any_running(self) -> bool:
		return self._supervisor.active_action_count > 0
	def offer_to_stop(self) -> None:
		"""For an action that is stuck."""
		if not self.is_any_running:
			self._show_alert(_NONE_RUNNING)
		elif self._ask('Stop', 'Keep running'):
			self._supervisor.stop_actions()
	def confirm_quit(self) -> bool:
		"""Whether fman may quit now. Asks only while an action runs."""
		if not self.is_any_running:
			return True
		if not self._ask('Stop and quit', 'Stay in ' + APP_NAME):
			return False
		self._supervisor.close()
		return True
	def _ask(self, stop: str, keep: str) -> bool:
		count = self._supervisor.active_action_count
		status = 'A Windows action is' if count == 1 \
			else '%d Windows actions are' % count
		return self._show_alert(
			'%s still running.\n\n%s' % (status, _CANNOT_UNDO),
			buttons=YES | NO, default_button=NO,
			button_texts={YES: stop, NO: keep}
		) == YES
