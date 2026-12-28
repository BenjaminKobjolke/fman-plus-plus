"""Capture the real Describe changes prompt and its saved completions."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)

from fman.impl.demo_scripts_listing import select_theme_steps


DESCRIBE_CHANGES_DEMO_ID = 74
DESCRIBE_CHANGES_DEMO_NAME = 'visual-describe-changes'
_MATCH_QUERY = 'NAME DATE'
_UNMATCHED_QUERY = 'zzzz-no-description-match'
_THEMES = (('Dark', 'dark'), ('Windows 11 Light', 'light'))


def _palette_command(title: str, hold: float = 1.8) -> tuple:
	return (
		PressKey('Ctrl+Shift+P'), Pause(0.6),
		Command(title), Pause(hold),
	)


def _prompt_steps(suffix: str) -> tuple:
	prefix = f'describe-changes-{suffix}'
	return (
		*_palette_command('Describe changes'), Pause(0.7),
		Screenshot(f'{prefix}-history'), Pause(0.6),
		TypeText(_MATCH_QUERY), Pause(1.0),
		Screenshot(f'{prefix}-filtered'), Pause(0.6),
		PressKey('Ctrl+A'), TypeText(_UNMATCHED_QUERY), Pause(1.0),
		Screenshot(f'{prefix}-empty'), Pause(0.6),
		PressKey('Ctrl+A'), TypeText(_MATCH_QUERY), Pause(1.0),
		PressKey('Down'), Pause(0.8),
		Screenshot(f'{prefix}-filled'), Pause(0.6),
		PressKey('Escape'), Pause(0.8),
	)


def _steps() -> tuple:
	steps = [
		Pause(1.5),
		*_palette_command('sign in to fman account', 2.5),
		PressKey('Return'), Pause(1.5),
		*_palette_command('select all', 1.0),
	]
	for theme, suffix in _THEMES:
		steps.extend(select_theme_steps(theme, 2.0))
		steps.extend(_prompt_steps(suffix))
	return tuple(steps)


DESCRIBE_CHANGES_CLIPS = {
	DESCRIBE_CHANGES_DEMO_ID: DemoScript(
		id=DESCRIBE_CHANGES_DEMO_ID,
		name=DESCRIBE_CHANGES_DEMO_NAME,
		steps=_steps(),
	),
}
