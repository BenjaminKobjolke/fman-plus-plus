"""Commands that switch the warning for programs named like documents."""
from core.disguised_programs import (
	CONFIRM_SETTING, FLAG_SETTING, is_confirm_enabled, is_flag_enabled
)
from core.file_colors import apply
from core.settings import save_setting, SETTINGS_FILE
from fman import ApplicationCommand, show_status_message


__all__ = ['ToggleDisguisedProgramColor', 'ToggleDisguisedProgramWarning']


def _report(label, enabled):
	state = 'on' if enabled else 'off'
	show_status_message('%s: %s' % (label, state), timeout_secs=3)


class ToggleDisguisedProgramColor(ApplicationCommand):
	aliases = ('Toggle disguised program color',)

	def __call__(self):
		enabled = not is_flag_enabled()
		save_setting(SETTINGS_FILE, FLAG_SETTING, enabled)
		for pane in self.window.get_panes():
			apply(pane)
		_report('Disguised program color', enabled)


class ToggleDisguisedProgramWarning(ApplicationCommand):
	aliases = ('Toggle disguised program warning',)

	def __call__(self):
		enabled = not is_confirm_enabled()
		save_setting(SETTINGS_FILE, CONFIRM_SETTING, enabled)
		_report('Disguised program warning', enabled)
