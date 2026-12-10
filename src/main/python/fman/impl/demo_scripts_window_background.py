"""Focused stills for the screenshot check of the native window background.

Demo 54 shows, once in Dark and once in Windows 11 Light, what Windows
paints in fman's window before Qt draws, as while restoring it from the
taskbar (#19799). Each swatch is white without that fix. The `-painted`
still is Qt's own rendering of the Dark theme to compare the dark swatch
against.
"""

from automated_screenshot_connector import DemoScript, Pause, Screenshot

from fman.impl.demo_scripts_listing import select_theme_steps
from fman.impl.demo_unpainted_window import (
	CloseUnpaintedWindow, ShowUnpaintedWindow,
)

WINDOW_BACKGROUND_CLIPS = {
	54: DemoScript(
		id=54,
		name='visual-window-background',
		steps=(
			Pause(1.5),
			*select_theme_steps('Dark', 2.5),
			ShowUnpaintedWindow('window-background-dark'), Pause(1.5),
			CloseUnpaintedWindow(), Pause(0.5),
			Screenshot('window-background-dark-painted'), Pause(0.5),
			# Plain 'Light' would select Finder Light, listed before it.
			*select_theme_steps('Windows 11 Light', 2.5),
			ShowUnpaintedWindow('window-background-light'), Pause(1.5),
			CloseUnpaintedWindow(), Pause(1.0),
		),
	),
}
