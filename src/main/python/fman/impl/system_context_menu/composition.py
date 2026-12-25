"""Put the parts of the Windows context menu together for the application."""

from fman.impl.system_context_menu.active_actions import ActiveActions
from fman.impl.system_context_menu.presenter import ContextMenuPresenter
from fman.impl.system_context_menu.quit_guard import QuitGuard
from fman.impl.system_context_menu.recovery import HelperSupervisor
from fman.impl.system_context_menu.settings import SystemContextMenuSetting
from fman.impl.util.settings import Settings
from typing import Callable, TYPE_CHECKING

if TYPE_CHECKING:
	from fman.impl.widgets import MainWindow

class SystemContextMenu:
	def __init__(
		self, window: 'MainWindow',
		report_error: Callable[[str, Exception], None],
		quit_: Callable[[], None], settings: Settings
	) -> None:
		self._supervisor = HelperSupervisor(report_error, parent=window)
		self.setting = SystemContextMenuSetting(
			settings, self._supervisor.cancel_menus
		)
		self.presenter = ContextMenuPresenter(
			self._supervisor, window, self.setting.is_enabled
		)
		self.active_actions = ActiveActions(
			self._supervisor, window.show_alert
		)
		self._quit_guard = QuitGuard(window, self.active_actions, quit_)
	def close(self) -> None:
		"""End all helpers, for ways to quit that cannot ask."""
		self._supervisor.close()
