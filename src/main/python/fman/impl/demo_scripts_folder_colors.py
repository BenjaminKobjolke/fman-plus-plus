"""Focused stills for folder colours and Find by colour result navigation.

The three folders it colours (archive, projects, reports) are seeded by
tools/create_media/run_fman_demo.bat; alpha and beta are nested under projects
for the Find by colour search. The stored colours vanish with the demo profile,
which that script wipes per launch.
"""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)
from fman.impl.demo_scripts_listing import select_theme_steps


def _color_steps(color):
	return (
		PressKey('Ctrl+Shift+P'), Pause(0.6),
		Command('Set folder colour'), Pause(1.2),
		Command(color), Pause(1.0),
	)


FOLDER_COLOR_CLIPS = {
	53: DemoScript(
		id=53,
		name='visual-folder-colors',
		steps=(
			Pause(1.5),
			PressKey('Ctrl+Shift+P'), Pause(0.7),
			TypeText('folder colour'), Pause(1.0),
			Screenshot('folder-colors-palette'), Pause(0.5),
			PressKey('Escape'), Pause(0.5),
			# Directories sort first, so Home lands on archive.
			PressKey('Home'), Pause(0.5),
			PressKey('Ctrl+Shift+P'), Pause(0.6),
			Command('Set folder colour'), Pause(1.2),
			Screenshot('folder-colors-picker'), Pause(0.5),
			Command('red'), Pause(1.0),
			PressKey('Down'), Pause(0.4),
			*_color_steps('blue'),
			PressKey('Down'), Pause(0.4),
			*_color_steps('purple'),
			# The cursor moves to the first file, so no coloured folder is
			# painted in the cursor colour.
			PressKey('Down'), Pause(0.8),
			Screenshot('folder-colors-listing'), Pause(0.5),
			*select_theme_steps('Windows 11 Light', 2.5),
			Screenshot('folder-colors-windows-11-light'), Pause(1.0),
			PressKey('Home'), Pause(0.5),
			PressKey('Down'), Pause(0.4),
			PressKey('Return'), Pause(1.2),
			PressKey('Home'), Pause(0.5),
			PressKey('Down'), Pause(0.5),
			*_color_steps('green'),
			PressKey('Ctrl+Up'), Pause(1.0),
			PressKey('Ctrl+Shift+P'), Pause(0.6),
			Command('Find by colour'), Pause(1.2),
			Command('green'), Pause(1.5),
			Screenshot('find-by-color-result-selected'), Pause(0.5),
			PressKey('Return'), Pause(2.5),
			Screenshot('find-by-color-parent-focused'), Pause(1.0),
		),
	),
}
