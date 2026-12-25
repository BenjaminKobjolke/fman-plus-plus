"""Stills for pending file search, content search and live filtering."""

from automated_screenshot_connector import (
	DemoScript, Pause, PressKey, Screenshot, TypeText,
)

from fman.impl.demo_typing_delay import CaptureWhileWaiting


def _search_steps(part: str, initial: str, more: str) -> tuple:
	prefix = f'typing-delay-{part}'
	return (
		PressKey('Ctrl+P'), Pause(1.0), TypeText(initial), Pause(1.5),
		Screenshot(f'{prefix}-before'),
		CaptureWhileWaiting(more, f'{prefix}-waiting'),
		Pause(1.0), Screenshot(f'{prefix}-result'),
		PressKey('Escape'), Pause(1.0),
	)


TYPING_DELAY_CLIPS = {
	71: DemoScript(
		id=71, name='visual-typing-delay',
		steps=(
			Pause(2.0),
			*_search_steps('files', '@', 'notes'),
			*_search_steps('files-empty', '@', 'zzzzzz-no-match'),
			*_search_steps('contents', '#the', ' demo'),
			Screenshot('typing-delay-filter-before'),
			CaptureWhileWaiting(
				'rep', 'typing-delay-filter-waiting', press_return=True,
			),
			Pause(1.5), Screenshot('typing-delay-filter-opened'), Pause(0.5),
		),
	),
}
