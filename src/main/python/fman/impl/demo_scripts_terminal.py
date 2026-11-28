"""Capture the F9 UNC fix from upstream #607 / #18396."""

from automated_screenshot_connector import DemoScript, Pause, PressKey

from fman.impl.demo import ScreenStill
from fman.impl.demo_terminal_windows import (
	CloseNewTerminalWindows,
	RaiseNewTerminalWindows,
	RememberTerminalWindows,
)


TERMINAL_CLIPS = {
	35: DemoScript(
		id=35,
		name='terminal-unc',
		steps=(
			Pause(1.5),
			ScreenStill('terminal-unc-pane'),
			RememberTerminalWindows(),
			PressKey('F9'),
			Pause(3.0),
			RaiseNewTerminalWindows(),
			Pause(1.0),
			ScreenStill('terminal-unc-console', terminal_window=True),
			Pause(1.0),
			CloseNewTerminalWindows(),
			Pause(1.0),
		),
	),
}
