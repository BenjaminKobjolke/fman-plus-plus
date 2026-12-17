"""Focused Qt stills of a seeded local directory containing 5,000 files."""

from automated_screenshot_connector import DemoScript, Pause, PressKey, Screenshot

LARGE_LOCAL_CLIPS = {
	61: DemoScript(
		id=61,
		name='visual-large-local-folder',
		steps=(
			Pause(8.0),
			PressKey('Home'), Pause(1.0),
			Screenshot('large-local-folder-top'), Pause(0.5),
			PressKey('End'), Pause(3.0),
			Screenshot('large-local-folder-bottom'), Pause(0.5),
		),
	),
}
