"""Focused stills for Go To, archive extraction and settings-save checks."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)
from fman.impl.demo import (
	AddNewConsoleDefault, ChangeDemoEnvironmentValue, ScreenStill,
	ShowSavedSettings,
)

VISUAL_VALIDATION_CLIPS = {
	38: DemoScript(
		id=38,
		name='visual-goto-multiword',
		steps=(
			Pause(1.5), PressKey('Ctrl+P'), Pause(1.6),
			PressKey('Ctrl+A'), TypeText('fman plugins'), Pause(1.0),
			Screenshot('goto-multiword-suggestion'), Pause(1.0),
		),
	),
	39: DemoScript(
		id=39,
		name='visual-archive-progress',
		steps=(
			Pause(1.5), PressKey('Return'), Pause(1.2), PressKey('F5'),
			Pause(1.8), PressKey('Return'), Pause(1.0),
			Screenshot('archive-extraction-progress'), Pause(0.3),
			PressKey('Escape'), Pause(1.5),
		),
	),
	40: DemoScript(
		id=40,
		name='visual-settings-save-new-default',
		steps=(
			Pause(1.5),
			Screenshot('settings-before-save'),
			AddNewConsoleDefault(
				'src/main/resources/base/Plugins/Core/'
				'Core Settings (Windows).json',
			),
			Pause(0.5),
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Command('Increase font size'), Pause(0.4),
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Command('Increase font size'), Pause(0.4),
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Command('Increase font size'), Pause(0.4),
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Command('Increase font size'),
			Pause(1.0),
			Screenshot('settings-after-save'),
			ShowSavedSettings(),
			Pause(1.5),
			Screenshot('settings-saved-values'),
			Pause(0.5),
		),
	),
	41: DemoScript(
		id=41,
		name='visual-environment-refresh',
		steps=(
			Pause(1.5),
			PressKey('Ctrl+P'), Pause(1.6),
			TypeText('%FMAN_REFRESH_TEST%'), Pause(0.8),
			PressKey('Return'), Pause(2.0),
			ScreenStill('environment-refresh-before'),
			ChangeDemoEnvironmentValue(), Pause(0.8),
			PressKey('Ctrl+P'), Pause(1.6),
			TypeText('%FMAN_REFRESH_TEST%'), Pause(0.8),
			PressKey('Return'), Pause(2.0),
			ScreenStill('environment-refresh-after'), Pause(0.5),
		),
	),
	42: DemoScript(
		id=42,
		name='visual-unsupported-plugin-command',
		steps=(
			Pause(1.5), PressKey('Ctrl+Shift+P'), Pause(0.7),
			Command('Unavailable demo command'), Pause(0.7),
			Screenshot('unsupported-command-unavailable'), Pause(0.5),
		),
	),
}
