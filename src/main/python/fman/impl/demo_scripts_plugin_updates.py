"""Focused stills of the real local-fixture plugin picker and update prompt."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot,
)
from fman.impl.demo_scripts_listing import select_theme_steps

DEMO_ID = 57
DEMO_NAME = 'visual-plugin-updates'
INSTALL_COMMAND = 'Install plugin'
UPDATE_COMMAND = 'Check for plugin updates'
THEME_SETTLE_S = 2.5
UI_SETTLE_S = 1.5


def _capture_steps(theme: str, suffix: str) -> tuple[object, ...]:
	return (
		*select_theme_steps(theme, THEME_SETTLE_S),
		PressKey('Ctrl+Shift+P'), Pause(0.7),
		Command(INSTALL_COMMAND), Pause(UI_SETTLE_S),
		Screenshot(f'plugin-update-picker-{suffix}'), Pause(0.5),
		PressKey('Escape'), Pause(0.5),
		PressKey('Ctrl+Shift+P'), Pause(0.7),
		Command(UPDATE_COMMAND), Pause(UI_SETTLE_S),
		Screenshot(f'plugin-update-prompt-{suffix}'), Pause(0.5),
		PressKey('Escape'), Pause(0.5),
	)


PLUGIN_UPDATE_CLIPS = {
	DEMO_ID: DemoScript(
		id=DEMO_ID,
		name=DEMO_NAME,
		steps=(
			Pause(UI_SETTLE_S),
			*_capture_steps('Dark', 'dark'),
			*_capture_steps('Windows 11 Light', 'light'),
		),
	),
}
