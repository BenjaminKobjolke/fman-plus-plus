"""Persist the layout of the item colour actions in Core settings."""
from enum import StrEnum

from core.settings import SETTINGS_FILE, get_setting, save_setting


MANUAL_COLOR_MENU_STYLE_SETTING = 'manual_color_menu_style'


class ColorMenuStyle(StrEnum):
	"""The two supported layouts for colour actions in the item menu."""

	COMMANDS = 'commands'
	SUBMENU = 'submenu'


def get_color_menu_style() -> ColorMenuStyle:
	value = get_setting(SETTINGS_FILE, MANUAL_COLOR_MENU_STYLE_SETTING)
	if value == ColorMenuStyle.SUBMENU:
		return ColorMenuStyle.SUBMENU
	return ColorMenuStyle.COMMANDS


def save_color_menu_style(style: ColorMenuStyle) -> None:
	save_setting(SETTINGS_FILE, MANUAL_COLOR_MENU_STYLE_SETTING, style.value)
