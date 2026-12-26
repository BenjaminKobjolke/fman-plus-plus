"""Display the outcome of a manual account sync."""
from fman import clear_status_message, show_alert, show_status_message

from core.settings import SETTINGS_FILE, get_setting


SYNC_RESULT_DIALOG_SETTING = 'sync_result_dialog'
_RESULT_TIMEOUT_SECS = 5


def is_enabled() -> bool:
	return get_setting(SETTINGS_FILE, SYNC_RESULT_DIALOG_SETTING, False) is True


def show_sync_result(message: str) -> None:
	if is_enabled():
		clear_status_message()
		show_alert(message)
	else:
		show_status_message(message, timeout_secs=_RESULT_TIMEOUT_SECS)
