"""Focused Qt stills of the real window glass transparency warning."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot,
)
from fman.impl.demo_scripts_listing import select_theme_steps

DEMO_ID = 55
DEMO_NAME = 'visual-window-glass-transparency'
ALERT_COMMAND = 'Demo glass transparency alert'


def _alert_steps(theme: str, suffix: str) -> tuple[object, ...]:
	return (
		*select_theme_steps(theme, 2.5),
		PressKey('Ctrl+Shift+P'), Pause(0.7),
		Command(ALERT_COMMAND), Pause(1.0),
		Screenshot(f'window-glass-transparency-{suffix}'), Pause(1.0),
		# QMessageBox has no Escape-role button in this two-accept-button alert.
		# Tab from Open settings to OK, then dismiss without launching Settings.
		PressKey('Tab'), Pause(0.2), PressKey('Return'), Pause(1.5),
		Screenshot(f'window-glass-dismissed-{suffix}'), Pause(1.0),
	)


WINDOW_GLASS_CLIPS = {
	DEMO_ID: DemoScript(
		id=DEMO_ID,
		name=DEMO_NAME,
		steps=(
			Pause(1.5),
			*_alert_steps('Dark', 'dark'),
			*_alert_steps('Windows 11 Light', 'light'),
			Pause(1.0),
		),
	),
}
