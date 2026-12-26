"""Label the chosen files and folders and choose how the menu shows this."""
from core.color_menu_settings import (
	ColorMenuStyle, get_color_menu_style, save_color_menu_style
)
from core.commands.folder_colors import apply_item_color, choose_color
from core.folder_colors import NO_COLOR, is_color_name
from core.quicksearch_matchers import contains_words, matched_in_order
from fman import (
	DirectoryPaneCommand, QuicksearchItem, show_quicksearch, show_status_message
)


__all__ = [
	'ApplyItemColorFromMenu', 'ChooseColorMenuStyle', 'ClearItemColor',
	'ClearItemColorFromMenu', 'SetItemColor', 'SetItemColorFromMenu'
]

COLOR_MENU_COMMANDS = frozenset({
	'apply_item_color_from_menu', 'clear_item_color_from_menu',
	'set_item_color_from_menu'
})

_NO_ITEM_MESSAGE = 'No item selected.'
_CHOOSE_LAYOUT_TITLE = 'Choose colour menu layout'
_LAYOUT_TITLES = {
	ColorMenuStyle.COMMANDS: 'Set colour and Clear colour',
	ColorMenuStyle.SUBMENU: 'Colour submenu',
}


def _layout_items(query: str) -> list[QuicksearchItem]:
	if not query.strip():
		return [
			QuicksearchItem(style, title)
			for style, title in _LAYOUT_TITLES.items()
		]
	return matched_in_order(
		(contains_words,), [(title, style) for style, title in _LAYOUT_TITLES.items()],
		query, QuicksearchItem
	)


def _show_color_action(command: DirectoryPaneCommand, style: ColorMenuStyle) -> bool:
	return get_color_menu_style() == style and bool(command.get_chosen_files())


class _ItemColorCommand(DirectoryPaneCommand):
	"""Resolve the chosen rows before a command opens a picker or changes labels."""

	def _chosen_items(self) -> list[str]:
		items = self.get_chosen_files()
		if not items:
			show_status_message(_NO_ITEM_MESSAGE, timeout_secs=3)
		return items


class SetItemColor(_ItemColorCommand):
	"""Open the shared colour picker for the chosen items."""

	aliases = ('Set colour', 'Set item colour')

	def __call__(self) -> None:
		items = self._chosen_items()
		if not items:
			return
		color = choose_color()
		if color is not None:
			apply_item_color(self.pane, items, None if color == NO_COLOR else color)


class ClearItemColor(_ItemColorCommand):
	"""Remove explicit colour labels from the chosen items."""

	aliases = ('Clear colour', 'Clear item colour')

	def __call__(self) -> None:
		items = self._chosen_items()
		if items:
			apply_item_color(self.pane, items, None)


class ChooseColorMenuStyle(DirectoryPaneCommand):
	"""Choose the layout used the next time the item menu opens."""

	aliases = (_CHOOSE_LAYOUT_TITLE,)

	def __call__(self) -> None:
		current = tuple(_LAYOUT_TITLES).index(get_color_menu_style())
		result = show_quicksearch(
			_layout_items, item=current, title=_CHOOSE_LAYOUT_TITLE
		)
		if result and isinstance(result[1], str) and result[1] in ColorMenuStyle:
			save_color_menu_style(ColorMenuStyle(result[1]))


class SetItemColorFromMenu(SetItemColor):
	"""Offer the picker in the two-command layout."""

	def is_visible(self) -> bool:
		return _show_color_action(self, ColorMenuStyle.COMMANDS)


class ClearItemColorFromMenu(ClearItemColor):
	"""Offer Clear colour in the two-command layout."""

	def is_visible(self) -> bool:
		return _show_color_action(self, ColorMenuStyle.COMMANDS)


class ApplyItemColorFromMenu(_ItemColorCommand):
	"""Apply one of the submenu's direct choices."""

	def is_visible(self) -> bool:
		return _show_color_action(self, ColorMenuStyle.SUBMENU)

	def __call__(self, color: str) -> None:
		if color != NO_COLOR and not is_color_name(color):
			return
		items = self._chosen_items()
		if items:
			apply_item_color(self.pane, items, None if color == NO_COLOR else color)
