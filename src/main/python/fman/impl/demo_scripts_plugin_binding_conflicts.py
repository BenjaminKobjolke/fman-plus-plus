"""Focused Qt stills showing the real plugin shortcut conflict checklist."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot,
)
from fman.impl.demo_scripts_listing import select_theme_steps


DEMO_ID = 56
DEMO_NAME = 'visual-plugin-binding-conflicts'
INSTALL_COMMAND = 'Install shortcut conflict sample'
CHECKED_DARK = 'plugin-binding-conflicts-checked-dark'
UNTICKED_DARK = 'plugin-binding-conflicts-space-unticked-dark'
CANCELLED_DARK = 'plugin-binding-conflicts-cancelled-dark'
CHECKED_LIGHT = 'plugin-binding-conflicts-checked-light'
UNTICKED_LIGHT = 'plugin-binding-conflicts-space-unticked-light'
CANCELLED_LIGHT = 'plugin-binding-conflicts-cancelled-light'
MODAL_PAINT_S = 1.0
THEME_SETTLE_S = 2.5


def _review_steps(checked: str, unticked: str,
		cancelled: str) -> tuple[object, ...]:
	return (
		PressKey('Ctrl+Shift+P'), Pause(0.7),
		Command(INSTALL_COMMAND), Pause(MODAL_PAINT_S),
		Screenshot(checked), Pause(0.5),
		PressKey('Home'), PressKey('Space'), Pause(0.3),
		Screenshot(unticked), Pause(0.5),
		PressKey('Escape'), Pause(1.0),
		Screenshot(cancelled), Pause(0.5),
	)


PLUGIN_BINDING_CONFLICT_CLIPS = {
	DEMO_ID: DemoScript(
		id=DEMO_ID,
		name=DEMO_NAME,
		steps=(
			Pause(1.5),
			*select_theme_steps('Dark', THEME_SETTLE_S),
			*_review_steps(CHECKED_DARK, UNTICKED_DARK,
				CANCELLED_DARK),
			*select_theme_steps('Windows 11 Light', THEME_SETTLE_S),
			*_review_steps(CHECKED_LIGHT, UNTICKED_LIGHT,
				CANCELLED_LIGHT),
			Pause(1.0),
		),
	),
}
