"""Commands for checking and applying third-party plugin updates."""
from core.fman_api import FmanApiError
from core.plugin_installation import _get_thirdparty_plugins
from core.plugin_updates import (
	CHECK_ON_STARTUP_SETTING, PluginVersionStatus, VersionState,
	apply_update, check_installed, is_enabled
)
from core.settings import SETTINGS_FILE, save_setting
from fman import (
	ApplicationCommand, NO, YES, load_json, save_json, show_alert,
	show_status_message
)
from urllib.error import URLError


__all__ = ['CheckForPluginUpdates', 'ToggleCheckPluginUpdatesOnStartup']

UPDATE_CHECK_FILE = 'Plugin Update Check.json'


class CheckForPluginUpdates(ApplicationCommand):
	aliases = ('Check for plugin updates',)

	def __call__(self, silent: bool = False) -> None:
		if silent and not is_enabled(CHECK_ON_STARTUP_SETTING):
			return
		plugin_dirs = _get_thirdparty_plugins()
		if not plugin_dirs:
			if not silent:
				show_alert("You don't seem to have any plugins installed.")
			return

		from core.commands.plugins import StatusMessage
		with StatusMessage('Checking plugins for updates...'):
			statuses = check_installed(plugin_dirs)

		lines = [_status_line(status) for status in statuses]
		outdated = [
			status for status in statuses
			if status.state == VersionState.UPDATE_AVAILABLE
		]
		if not outdated:
			if not silent:
				show_alert('All plugins are up to date.\n\n' + '\n'.join(lines))
			return

		announced = {status.name: status.latest for status in outdated}
		settings = load_json(UPDATE_CHECK_FILE, default={})
		if silent and settings.get('announced') == announced:
			return
		settings['announced'] = announced
		save_json(UPDATE_CHECK_FILE)
		answer = show_alert(
			'\n'.join(lines) + '\n\nUpdate %d plugin(s) now?' % len(outdated),
			YES | NO, NO
		)
		if answer & YES:
			show_alert(_apply_updates(outdated, self.window))


class ToggleCheckPluginUpdatesOnStartup(ApplicationCommand):
	aliases = ('Toggle plugin update check on startup',)

	def __call__(self) -> None:
		enabled = not is_enabled(CHECK_ON_STARTUP_SETTING)
		save_setting(SETTINGS_FILE, CHECK_ON_STARTUP_SETTING, enabled)
		state = 'on' if enabled else 'off'
		show_status_message(
			'Plugin update check on startup: ' + state, timeout_secs=3
		)


def _apply_updates(outdated: list, window) -> str:
	updated = []
	failed = []
	for status in outdated:
		try:
			if apply_update(status, window):
				updated.append('%s (%s)' % (status.name, status.latest))
			else:
				failed.append(status.name)
		except (URLError, OSError, ValueError, FmanApiError):
			failed.append(status.name)
	parts = []
	if updated:
		parts.append('Updated: ' + ', '.join(updated))
	if failed:
		parts.append('Could not update: ' + ', '.join(failed))
	return '\n'.join(parts)


def _status_line(status: PluginVersionStatus) -> str:
	line = '%s: %s' % (status.name, status.hint())
	state_labels = {
		VersionState.NO_RELEASE: 'no release',
		VersionState.CHECK_FAILED: 'check failed',
		VersionState.UNKNOWN_SOURCE: 'unknown source',
	}
	state_label = state_labels.get(status.state)
	return line + (' · ' + state_label if state_label else '')
