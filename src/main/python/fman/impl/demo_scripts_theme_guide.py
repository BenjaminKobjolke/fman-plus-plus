"""Focused stills of generated theme guides and a copied theme's glass.

Demo 58 starts with guide output and the previous copy removed from its
throwaway profile. Demo startup generates the guides before listing Themes.
"""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)
from fman.impl.demo import ScreenStill
from fman.impl.demo_scripts_listing import select_theme_steps

DEMO_ID = 58
DEMO_NAME = 'visual-theme-guide'
FIXTURE_THEME = 'Demo Glass'
# Space toggles selection; wildcards narrow the list without typing spaces.
COPY_FILTER = 'Demo*Glass*copy.json'


def _palette_steps(command: str, wait_s: float) -> tuple[object, ...]:
	return (
		PressKey('Ctrl+Shift+P'), Pause(0.6),
		Command(command), Pause(wait_s),
	)


def _view_file_steps(
	file_filter: str, still: str, *before_still: object,
	selected_still: str | None = None,
) -> tuple[object, ...]:
	steps: list[object] = [
		TypeText(file_filter), Pause(0.8),
		# A filter does not guarantee that its remaining row has the cursor.
		PressKey('Home'), Pause(0.5),
	]
	if selected_still is not None:
		steps.extend((Screenshot(selected_still), Pause(0.5)))
	return (
		*steps,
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
			PressKey('Tab'), Pause(0.8),
			Screenshot('theme-guide-folder'), Pause(0.5),
			*_view_file_steps('AGENTS', 'theme-guide-agents-md'),
			TypeText('.fman'), Pause(0.8),
			PressKey('Home'), Pause(0.5),
			PressKey('Return'), Pause(1.5),
			*_view_file_steps('theme.schema.json', 'theme-guide-schema'),
			PressKey('Backspace'), Pause(1.5),
			*select_theme_steps(FIXTURE_THEME, 2.5),
			ScreenStill('theme-guide-source-glass'), Pause(1.0),
			*_palette_steps('new theme from current', 2.0),
			Screenshot('theme-guide-new-theme-prompt'), Pause(0.5),
			PressKey('Return'), Pause(2.0),
			# Cancel the unconfigured-editor alert after the copy is saved.
			PressKey('Escape'), Pause(2.0),
			ScreenStill('theme-guide-copy-active'), Pause(1.0),
			*_view_file_steps(
				COPY_FILTER, 'theme-guide-copy-json',
				PressKey('End'), Pause(0.8),
				selected_still='theme-guide-copy-file',
			),
			Pause(1.0),
		),
	),
}
