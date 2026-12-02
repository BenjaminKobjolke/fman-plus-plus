"""Focused stills for visual checks of Go To and archive extraction."""

from automated_screenshot_connector import (
	DemoScript, Pause, PressKey, Screenshot, TypeText,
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
}
