"""Palette command that deletes keys from the user's own Core Settings file.

Only the user's platform file is read (core/settings.py's load_user_json):
fman's merged view also holds the shipped defaults, which are not the user's
to reset. Deleting goes through save_setting(..., None), whose save restores
any shipped default, so a reset key falls back to it.
"""
from core.file_colors import apply
from core.quicksearch_matchers import contains_chars, \
	contains_chars_after_separator, matched_in_order
from core.setting_descriptions import SETTING_DESCRIPTIONS, \
	UNKNOWN_SETTING_DESCRIPTION
from core.settings import SETTINGS_FILE, load_user_json, save_setting
from fman import NO, YES, DirectoryPaneCommand, QuicksearchItem, show_alert, \
	show_quicksearch, show_status_message


__all__ = ['ResetCoreSettings']

NO_SETTINGS_MESSAGE = 'No Core settings stored.'
PICKER_TITLE = 'Reset Core setting'
CONFIRM_TEMPLATE = 'Reset "%s"?\n\n%s'
RESET_TEMPLATE = 'Reset %s. Some settings take effect after a restart.'
_MATCHERS = (contains_chars_after_separator('_'), contains_chars)


def _description(key: str) -> str:
	return SETTING_DESCRIPTIONS.get(key, UNKNOWN_SETTING_DESCRIPTION)


def _stored_keys() -> list[str]:
	return sorted(load_user_json(SETTINGS_FILE, dict))


def get_setting_items(query: str) -> list[QuicksearchItem]:
	return matched_in_order(
		_MATCHERS, [(key, key) for key in _stored_keys()], query,
		lambda key, text, highlight: QuicksearchItem(
			key, text, highlight, description=_description(key)
		)
	)


class ResetCoreSettings(DirectoryPaneCommand):
	aliases = ('Reset Core settings', 'Delete Core settings')

	def __call__(self):
		selected = 0
		while True:
			keys = _stored_keys()
			if not keys:
				show_status_message(NO_SETTINGS_MESSAGE, timeout_secs=3)
				return
			result = show_quicksearch(
				get_setting_items, item=min(selected, len(keys) - 1),
				title=PICKER_TITLE
			)
			if not result:
				return
			key = result[1]
			selected = keys.index(key) if key in keys else 0
			if show_alert(
				CONFIRM_TEMPLATE % (key, _description(key)), YES | NO, NO
			) == YES:
				self._reset(key)

	def _reset(self, key: str) -> None:
		save_setting(SETTINGS_FILE, key, None)
		# Folder and file colors are painted from the settings; repaint now.
		for pane in self.pane.window.get_panes():
			apply(pane)
		show_status_message(RESET_TEMPLATE % key)
