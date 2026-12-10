"""Expose fman state and command dispatch to the scripting API."""

from dataclasses import asdict
from typing import Any, Callable, Dict, Optional

from fman.impl.pane_tabs import tab_settings
from fman.impl.single_instance import panes_active_first
from fman.impl.util.qt.thread import run_in_main_thread
from fman.impl.startup_status import StartupStatus


class UnknownCommand(Exception):
	"""Raised when no pane or application command has the requested name."""


class InvalidPane(Exception):
	"""Raised when a command request selects a pane outside the current list."""


class ScriptingActions:
	def __init__(self, plugin_support: Any, main_window: Any,
			startup_status: StartupStatus,
			get_theme: Callable[[], str]) -> None:
		self._plugin_support = plugin_support
		self._main_window = main_window
		self._startup_status = startup_status
		self._get_theme = get_theme

	@run_in_main_thread
	def get_state(self) -> Dict[str, Any]:
		panes = panes_active_first(self._plugin_support, self._main_window)
		return {
			'active_pane': 0,
			'startup': asdict(self._startup_status),
			'theme': self._get_theme(),
			'panes': [
				{
					'path': pane.get_path(),
					'cursor': pane.get_file_under_cursor(),
					'selection': pane.get_selected_files(),
					**tab_settings(pane._widget.get_tabs(), pane.get_path()),
				}
				for pane in panes
			],
		}

	def get_commands(self, config: Any) -> Dict[str, Any]:
		panes = self._plugin_support.get_panes()
		pane_commands = set()
		for pane in panes:
			pane_commands.update(pane.get_commands())
		allowed = None if config.allow_all_commands else sorted(config.allowed_commands)
		return {
			'pane': sorted(pane_commands),
			'application': sorted(self._plugin_support.get_application_commands()),
			'allowed': allowed,
		}

	def run_command(self, name: str, args: Dict[str, Any],
			pane_index: Optional[int]) -> None:
		if name in self._plugin_support.get_application_commands():
			self._plugin_support.run_application_command(name, args)
		else:
			pane = self._get_pane(pane_index)
			if name in pane.get_commands():
				pane.run_command(name, args)
			else:
				raise UnknownCommand(name)

	@run_in_main_thread
	def _get_pane(self, pane_index: Optional[int]) -> Any:
		return get_pane(self._plugin_support, self._main_window, pane_index)


def get_pane(plugin_support, main_window, pane_index):
	panes = panes_active_first(plugin_support, main_window)
	if pane_index is None:
		pane_index = 0
	if not isinstance(pane_index, int) or isinstance(pane_index, bool):
		raise InvalidPane('Pane index must be an integer.')
	if pane_index < 0:
		raise InvalidPane('Pane index is out of range.')
	try:
		return panes[pane_index]
	except IndexError:
		raise InvalidPane('Pane index is out of range.') from None
