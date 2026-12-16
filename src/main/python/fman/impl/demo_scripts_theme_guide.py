"""Focused stills of the generated theme guide and a copied theme's glass.

run_fman_demo.bat deletes the guide files from the demo profile's Themes
folder, seeds the Demo Glass fixture theme (glass: medium) and opens that
folder in the right pane, so the stills show what startup wrote and what New
theme from current copies. See docs/DEMOS.md.
"""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)
from fman.impl.demo import ScreenStill
from fman.impl.demo_scripts_listing import select_theme_steps

DEMO_ID = 58
DEMO_NAME = 'visual-theme-guide'
FIXTURE_THEME = 'Demo Glass'
# Core binds Space to toggle_selection, so a filter must not contain one.
# 'Demo Glass copy.json' sorts before 'Demo Glass.json' (space before dot),
# so this filter puts the cursor on the copy.
COPY_FILTER = 'Glass'


def _palette_steps(command: str, wait_s: float) -> tuple[object, ...]:
	return (
		PressKey('Ctrl+Shift+P'), Pause(0.6),
		Command(command), Pause(wait_s),
	)


def _view_file_steps(
	file_filter: str, still: str, *before_still: object,
) -> tuple[object, ...]:
	# View file opens the text viewer in this pane; the first Escape closes
	# it, the second clears the filter that put the cursor on the file.
	return (
		TypeText(file_filter), Pause(0.8),
		*_palette_steps('view file', 2.0),
		*before_still,
		Screenshot(still), Pause(0.5),
		PressKey('Escape'), Pause(0.8),
		PressKey('Escape'), Pause(0.5),
	)


THEME_GUIDE_CLIPS = {
	DEMO_ID: DemoScript(
		id=DEMO_ID,
		name=DEMO_NAME,
		steps=(
			Pause(1.5),
			# The batch file opened the Themes folder in the right pane.
			PressKey('Tab'), Pause(0.8),
			Screenshot('theme-guide-folder'), Pause(0.5),
			*_view_file_steps('AGENTS', 'theme-guide-agents-md'),
			TypeText('.fman'), Pause(0.8),
			PressKey('Return'), Pause(1.5),
			Screenshot('theme-guide-schema'), Pause(0.5),
			PressKey('Backspace'), Pause(1.5),
			*select_theme_steps(FIXTURE_THEME, 2.5),
			# A screen still, so the desktop behind the glass is in it.
			ScreenStill('theme-guide-source-glass'), Pause(1.0),
			*_palette_steps('new theme from current', 2.0),
			Screenshot('theme-guide-new-theme-prompt'), Pause(0.5),
			PressKey('Return'), Pause(2.0),
			# No editor is configured in the demo profile; Cancel on its
			# alert keeps an external editor off camera.
			PressKey('Escape'), Pause(2.0),
			ScreenStill('theme-guide-copy-active'), Pause(1.0),
			# glass is written after every color, so jump to the file's end.
			*_view_file_steps(
				COPY_FILTER, 'theme-guide-copy-json', PressKey('End'), Pause(0.8),
			),
			Pause(1.0),
		),
	),
}
