"""Focused compact and thumbnail selection recordings."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)


def _selection_steps(view):
	steps = [Pause(2.0)]
	if view == 'thumbnail':
		steps.extend((
			PressKey('Ctrl+Shift+P'), Pause(0.7),
			Command('Toggle thumbnail view'), Pause(2.0),
		))
	else:
		steps.extend((
			PressKey('Ctrl+Shift+P'), Pause(0.7),
			Command('Toggle compact view'), Pause(1.5),
		))
	steps.extend((
		PressKey('Escape'), Pause(0.5), Screenshot(f'{view}-selection-baseline'),
	))
	for command, mask, still in (
		('Select group', '*.jpg', 'pattern'),
		('Invert selection', None, 'inverted'),
		('Deselect group', '*.txt', 'deselected-mask'),
	):
		steps.extend((
			PressKey('Ctrl+Shift+P'), Pause(0.7), Command(command), Pause(1.8),
		))
		if mask:
			steps.extend((TypeText(mask), Pause(0.3), PressKey('Return')))
		steps.extend((Pause(1.0), Screenshot(f'{view}-selection-{still}')))
	# Select again so Deselect visibly clears a nonempty selection.
	steps.extend((
		PressKey('Ctrl+Shift+P'), Pause(0.7), Command('Select group'), Pause(1.8),
		TypeText('*.jpg'), Pause(0.3), PressKey('Return'), Pause(1.0),
		PressKey('Ctrl+Shift+P'), Pause(0.7), Command('Deselect'), Pause(1.0),
		Screenshot(f'{view}-selection-cleared'), Pause(0.5),
	))
	return tuple(steps)


SELECTION_CLIPS = {
	66: DemoScript(
		id=66, name='visual-compact-selection',
		steps=_selection_steps('compact'),
	),
	67: DemoScript(
		id=67, name='visual-thumbnail-selection',
		steps=_selection_steps('thumbnail'),
	),
}
