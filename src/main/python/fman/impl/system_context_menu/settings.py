"""Whether fman's context menu has the Windows submenu. Off by default."""

from fman.impl.util.settings import Settings
from typing import Callable

# In Local/Settings.json. Only True, the value that is not the default, is saved.
SETTING = 'windows_system_context_menu'
_ON_MESSAGE = 'Windows system context menu on.'
_OFF_MESSAGE = 'Windows system context menu off.'

class SystemContextMenuSetting:
	def __init__(
		self, settings: Settings, cancel_menus: Callable[[], None]
	) -> None:
		self._settings = settings
		self._cancel_menus = cancel_menus
	def is_enabled(self) -> bool:
		return self._settings.get(SETTING, False) is True
	def toggle(self) -> str:
		"""Returns the message to show."""
		enabled = not self.is_enabled()
		if enabled:
			self._settings[SETTING] = True
		else:
			self._settings.pop(SETTING)
		self._settings.flush()
		if not enabled:
			# A script can toggle this while a menu is open.
			self._cancel_menus()
		return _ON_MESSAGE if enabled else _OFF_MESSAGE
