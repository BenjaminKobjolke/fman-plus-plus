"""Manual name colors for item URLs in Core Settings.json.

Keep the folder_colors key so profiles retain their existing folder labels.
"""
from threading import RLock
from typing import Callable, Optional, Sequence, TypeGuard

from core.settings import SETTINGS_FILE, get_setting, save_setting
from fman.impl.themes import (
	FOLDER_BLUE_FG, FOLDER_GREEN_FG, FOLDER_ORANGE_FG, FOLDER_PURPLE_FG,
	FOLDER_RED_FG, FOLDER_YELLOW_FG
)


FOLDER_COLORS_SETTING = 'folder_colors'
# Insertion order is the order the picker lists them in.
COLOR_TOKENS = {
	'red': FOLDER_RED_FG,
	'orange': FOLDER_ORANGE_FG,
	'yellow': FOLDER_YELLOW_FG,
	'green': FOLDER_GREEN_FG,
	'blue': FOLDER_BLUE_FG,
	'purple': FOLDER_PURPLE_FG,
}
NO_COLOR = 'none'
_COLORS_LOCK = RLock()


def is_color_name(value: object) -> TypeGuard[str]:
	return isinstance(value, str) and value in COLOR_TOKENS


def load_colors() -> dict[str, str]:
	"""The stored map, without entries a hand edit made unusable."""
	value = get_setting(SETTINGS_FILE, FOLDER_COLORS_SETTING, {})
	if not isinstance(value, dict):
		return {}
	return {
		url: name for url, name in value.items()
		if isinstance(url, str) and is_color_name(name)
	}


def make_colorer(
	colors: dict[str, str]
) -> Optional[Callable[[str], Optional[str]]]:
	if not colors:
		return None
	return lambda url: COLOR_TOKENS.get(colors.get(url))


def set_colors(urls: Sequence[str], name: Optional[str]) -> None:
	"""Set or clear the explicit name color of each item URL."""
	with _COLORS_LOCK:
		colors = load_colors()
		for url in urls:
			if name is None:
				colors.pop(url, None)
			else:
				colors[url] = name
		_save_colors(colors)


def update_colors(transform: Callable[[dict[str, str]], dict[str, str]]) -> bool:
	"""Apply a batch to the latest mapping and save only if it changed."""
	with _COLORS_LOCK:
		colors = load_colors()
		updated = transform(colors)
		if updated == colors:
			return False
		_save_colors(updated)
		return True


def _save_colors(colors: dict[str, str]) -> None:
	save_setting(SETTINGS_FILE, FOLDER_COLORS_SETTING, colors or None)
