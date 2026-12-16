"""Capture external UNC terminals and the terminal mounted inside a pane."""

from automated_screenshot_connector import (
	DemoScript, Pause, PressKey, Screenshot, TypeText,
)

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
	59: DemoScript(
		id=59,
		name='visual-pane-terminal',
		steps=(
			Pause(2.0),
			Screenshot('pane-terminal-before'), Pause(0.5),
			PressKey('Shift+F9'), Pause(4.0),
			Screenshot('pane-terminal-prompt'), Pause(0.5),
			TypeText('echo FMAN-PANE-OUTPUT'),
			PressKey('Return'), Pause(2.0),
			Screenshot('pane-terminal-output'), Pause(0.5),
			PressKey('Shift+F9'), Pause(2.0),
			Screenshot('pane-terminal-closed'), Pause(0.5),
		),
	),
}
