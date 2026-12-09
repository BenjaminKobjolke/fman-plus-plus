"""Persist and apply the Miller-columns settings: file previews, and whether
Tab leaves the columns for the other pane."""

from core.settings import SETTINGS_FILE, get_setting, save_setting
from core.thumbnails import get_thumbnail_settings
from fman.impl.util.qt.thread import run_in_main_thread

PREVIEWS_KEY = 'miller_columns_previews'
TAB_SWITCHES_PANE_KEY = 'miller_columns_tab_switches_pane'


def tab_switches_pane():
	return get_setting(SETTINGS_FILE, TAB_SWITCHES_PANE_KEY, True) is not False


def previews_enabled():
	return get_setting(SETTINGS_FILE, PREVIEWS_KEY, False) is True


@run_in_main_thread
def set_previews_enabled(window, enabled):
	save_setting(SETTINGS_FILE, PREVIEWS_KEY, enabled)
	settings = get_thumbnail_settings() if enabled else None
	for pane in window.get_panes():
		pane._widget.set_miller_preview(enabled, settings)
