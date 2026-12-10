"""Focused stills for shell folders, Set text editor, plugin info,
navigation, archive, and settings checks."""

import os

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)
from fman.impl.demo import (
	AddNewConsoleDefault, ChangeDemoEnvironmentValue, ScreenStill,
	ChooseContextMenuAction, CloseNativeDialogs, OpenContextMenu,
	OpenExplorerWindow, RaiseExplorerWindow,
	ShowSavedSettings, OpenPluginInfoDialog, ClosePluginInfoDialog,
)
from fman.impl.demo_scripts_listing import select_theme_steps


def cursor_focus_steps(theme):
	steps = [*select_theme_steps(theme, 0.8)]
	steps.extend((
		PressKey('Home'), PressKey('Tab'), PressKey('Home'), Pause(0.8),
		ScreenStill(f'cursor-pane-focus-{theme.lower().replace(" ", "-")}'),
		Pause(0.5),
		PressKey('Ctrl+Shift+P'), Pause(0.7),
		TypeText('select theme'), Pause(0.5),
		ScreenStill(f'cursor-popup-focus-{theme.lower().replace(" ", "-")}'),
		Pause(0.5), PressKey('Escape'), Pause(0.5),
		OpenExplorerWindow(os.path.abspath(os.path.join(
			os.path.dirname(__file__), '..', '..', '..', '..', '..',
			'media', 'demos', 'visual-cursor-focus',
		))),
		Pause(1.0), RaiseExplorerWindow('visual-cursor-focus'), Pause(0.8),
		ScreenStill(f'cursor-background-{theme.lower().replace(" ", "-")}'),
		Pause(0.5), CloseNativeDialogs(), Pause(1.0),
	))
	return tuple(steps)

VISUAL_VALIDATION_CLIPS = {
	52: DemoScript(
		id=52,
		name='visual-shell-folders',
		steps=(
			Pause(2.0),
			PressKey('Ctrl+Shift+P'), Pause(0.7),
			TypeText('autostart'), Pause(1.0),
			Screenshot('shell-folders-palette-autostart'), Pause(0.5),
			PressKey('Escape'), Pause(0.5),
			PressKey('Ctrl+P'), Pause(1.6),
			PressKey('Ctrl+A'),
			TypeText('shell:startup'), Pause(1.0),
			PressKey('Return'), Pause(2.0),
			Screenshot('shell-folders-goto-startup'), Pause(0.5),
			PressKey('Ctrl+P'), Pause(1.6),
			PressKey('Ctrl+A'),
			TypeText('shell:RecycleBinFolder'), Pause(1.0),
			PressKey('Return'), Pause(1.2),
			Screenshot('shell-folders-recycle-bin-alert'), Pause(0.5),
			PressKey('Return'), Pause(1.0),
		),
	),
	51: DemoScript(
		id=51,
		name='visual-quicksearch-handoff',
		steps=(
			Pause(2.0),
			PressKey('Ctrl+P'), Pause(1.7),
			Screenshot('quicksearch-goto-before-file-mention'), Pause(0.5),
			TypeText('@'), Pause(0.8),
			Screenshot('quicksearch-file-mention'), Pause(0.5),
			PressKey('Backspace'), Pause(0.8),
			Screenshot('quicksearch-goto-after-backspace'), Pause(0.5),
			TypeText('>'), Pause(0.8),
			Screenshot('quicksearch-command-palette'), Pause(0.5),
		),
	),
	50: DemoScript(
		id=50,
		name='visual-cursor-focus',
		steps=(
			Pause(2.0),
			*(step for theme in ('Light', 'Dark', 'High Contrast')
				for step in cursor_focus_steps(theme)),
		),
	),
	49: DemoScript(
		id=49,
		name='visual-set-text-editor',
		steps=(
			Pause(1.5),
			PressKey('Ctrl+Shift+P'), Pause(0.7),
			Command('Set text editor'), Pause(1.0),
			*(PressKey('Down') for _ in range(7)), Pause(0.5),
			ScreenStill('set-text-editor-choices'), Pause(0.5),
		),
	),
	48: DemoScript(
		id=48,
		name='visual-plugin-info-dialog',
		steps=(
			Pause(2.0),
			OpenPluginInfoDialog(
				'Plugin description: short',
				'# Favorites\n\n'
				'Keep useful folders close at hand.\n\n'
				'Choose a folder to add it to your favorites.',
			),
			Pause(0.8), ScreenStill('plugin-info-short'), Pause(0.4),
			ClosePluginInfoDialog(), Pause(0.5),
			OpenPluginInfoDialog(
				'Plugin description: long',
				'# Plugin overview\n\n'
				+ '\n\n'.join(
					'## Feature %02d\n\n'
					'Browse and manage your files with a focused set of '
					'commands. Each section describes a feature and its '
					'behavior in enough detail to demonstrate a long README.'
					% index
					for index in range(1, 19)
				),
			),
			Pause(0.8), ScreenStill('plugin-info-long'), Pause(0.4),
			ClosePluginInfoDialog(), Pause(0.5),
		),
	),
	47: DemoScript(
		id=47,
		name='visual-mega-folder-navigation',
		steps=(
			Pause(2.0),
			Screenshot('mega-sync-root'), Pause(0.5),
			PressKey('Ctrl+P'), Pause(1.7),
			TypeText(
				'C:\\Users\\XIDA\\Documents\\MEGA\\'
				'fman-19230-mega-visual-validation'
			), Pause(0.8),
			PressKey('Return'), Pause(2.0),
			Screenshot('mega-test-folder'), Pause(0.5),
		),
	),
	46: DemoScript(
		id=46,
		name='visual-compact-delete-command',
		steps=(
			Pause(1.5),
			PressKey('Ctrl+P'), Pause(1.7),
			TypeText(
				'D:\\GIT\\BenjaminKobjolke\\fman\\src\\main\\python'
				'\\fman\\impl'
			), Pause(1.7),
			PressKey('Return'), Pause(3.0),
			PressKey('Ctrl+Shift+P'), Pause(0.7),
			Command('Toggle compact view'), Pause(1.0),
			PressKey('Ctrl+Shift+P'), Pause(0.7),
			TypeText('Delete'), Pause(0.8),
			Screenshot('delete-command-in-compact-view'), Pause(0.5),
		),
	),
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
	43: DemoScript(
		id=43,
		name='visual-open-with-mapped-drive',
		steps=(
			Pause(3.0), PressKey('Home'), Pause(0.4),
			PressKey('Ctrl+A'), Pause(0.5),
			Screenshot('mapped-drive-path-in-fman'), Pause(1.0),
			OpenContextMenu(), Pause(0.8),
			Screenshot('mapped-drive-open-with-menu'), Pause(0.5),
			ChooseContextMenuAction('Open with...'), Pause(1.2),
			Screenshot('mapped-drive-app-picker'), Pause(0.5),
			TypeText('Explorer'), Pause(1.0), PressKey('Return'),
			Pause(2.0), RaiseExplorerWindow('open-with-mapped-drive'),
			Pause(0.5),
			ScreenStill(
				'mapped-drive-file-in-explorer', explorer_window=True,
			), Pause(1.0),
		),
	),
	44: DemoScript(
		id=44,
		name='visual-shift-selection-backtrack',
		steps=(
			Pause(3.0), PressKey('Home'), Pause(0.8),
			PressKey('Shift+Down'), Pause(0.8),
			PressKey('Shift+Down'), Pause(0.8),
			PressKey('Shift+Up'), Pause(1.0),
			Screenshot('shift-selection-backtrack'), Pause(0.5),
		),
	),
	45: DemoScript(
		id=45,
		name='visual-mtp-browser',
		steps=(
			Pause(3.0), PressKey('Tab'), Pause(1.0),
			Screenshot('mtp-device-entry'), Pause(0.5),
			PressKey('Home'),
			*(PressKey('Down') for _ in range(22)),
			PressKey('Return'), Pause(3.0),
			PressKey('Home'), PressKey('Return'), Pause(3.0),
			Screenshot('mtp-sample-folder'), Pause(0.5),
			PressKey('Home'), PressKey('Return'), Pause(2.0),
			PressKey('End'), Pause(0.5),
			Screenshot('mtp-sample-file'), Pause(0.5),
		),
	),
}
