"""Stills for both item-colour menu layouts and the visible label changes."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot,
)

from fman.impl.demo import ChooseContextMenuAction, OpenContextMenu
from fman.impl.demo_context_menu import OpenContextMenuSubmenu
from fman.impl.demo_scripts_listing import select_theme_steps


_LAYOUT_CHOOSER = 'Choose colour menu layout'
_COMMANDS_LAYOUT = 'Set colour and Clear colour'
_SUBMENU_LAYOUT = 'Colour submenu'
_SET_COLOUR = 'Set colour...'
_CLEAR_COLOUR = 'Clear colour'
_COLOUR_MENU = 'Colour'
_MIXED_MASK = 'folder/;labelled.txt'
_SETTLE_S = 0.8


def _palette(command: str):
	return PressKey('Ctrl+Shift+P'), Pause(0.6), Command(command), Pause(_SETTLE_S)


def _layout(choice: str):
	return (*_palette(_LAYOUT_CHOOSER), Command(choice), Pause(_SETTLE_S))


def _theme_scenario(theme: str, suffix: str):
	def still(name: str) -> Screenshot:
		return Screenshot(f'item-colors-{name}-{suffix}')

	return (
		*select_theme_steps(theme, 2.0),
		*_palette(_LAYOUT_CHOOSER),
		still('layout-chooser'), Command(_COMMANDS_LAYOUT), Pause(_SETTLE_S),
		# The neutral row keeps the cursor from painting over either selected name.
		PressKey('End'), Pause(_SETTLE_S),
		*_palette('Select group'), Command(_MIXED_MASK), Pause(_SETTLE_S),
		still('mixed-selection'),
		OpenContextMenu(), Pause(_SETTLE_S), still('commands-menu'),
		ChooseContextMenuAction(_SET_COLOUR), Pause(_SETTLE_S), still('picker'),
		Command('red'), Pause(_SETTLE_S),
		*_palette('Deselect'), still('labelled'),
		*_layout(_SUBMENU_LAYOUT),
		PressKey('Home'), Pause(_SETTLE_S),
		OpenContextMenu(), Pause(_SETTLE_S), still('submenu-root'),
		OpenContextMenuSubmenu(_COLOUR_MENU), Pause(_SETTLE_S),
		still('submenu-expanded'),
		ChooseContextMenuAction('Blue'), Pause(_SETTLE_S),
		PressKey('End'), Pause(_SETTLE_S), still('recolored'),
		*_layout(_COMMANDS_LAYOUT),
		PressKey('Home'), PressKey('Down'), Pause(_SETTLE_S),
		OpenContextMenu(), Pause(_SETTLE_S), still('clear-menu'),
		ChooseContextMenuAction(_CLEAR_COLOUR), Pause(_SETTLE_S),
		PressKey('End'), Pause(_SETTLE_S), still('file-cleared'),
		*_layout(_SUBMENU_LAYOUT),
		PressKey('Home'), Pause(_SETTLE_S),
		OpenContextMenu(), Pause(_SETTLE_S),
		OpenContextMenuSubmenu(_COLOUR_MENU), Pause(_SETTLE_S),
		ChooseContextMenuAction(_CLEAR_COLOUR), Pause(_SETTLE_S),
		PressKey('End'), Pause(_SETTLE_S), still('all-cleared'),
		*_layout(_COMMANDS_LAYOUT),
	)


ITEM_COLOR_CLIPS = {
	72: DemoScript(
		id=72,
		name='visual-item-colors',
		steps=(
			Pause(1.5),
			*_theme_scenario('Dark', 'dark'),
			*_theme_scenario('Windows 11 Light', 'light'),
		),
	),
}
