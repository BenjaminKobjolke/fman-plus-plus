"""Focused stills for Windows network Go To behavior."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, TypeText,
)
from fman.impl.demo_goto_network_steps import (
	DEMO_ID, DEMO_NAME, CAPTURE_SERVERS, CAPTURE_OVERVIEW_BACKSLASHES,
	CAPTURE_OVERVIEW_SLASHES, CAPTURE_SELECTED_SERVER,
	CAPTURE_SELECTED_SERVER_SHARES, CAPTURE_REMEMBERED_SHARE,
	CAPTURE_UNREACHABLE_ALERT, CAPTURE_HISTORY_RETAINED,
	PrepareNetworkDemo, ObserveNetworkDemo, CleanupNetworkDemo,
)


GOTO_NETWORK_CLIP = DemoScript(
	id=DEMO_ID,
	name=DEMO_NAME,
	steps=(
		PrepareNetworkDemo(), Pause(2),
		PressKey('Ctrl+P'), Pause(1.6),
		ObserveNetworkDemo(CAPTURE_SERVERS, 'search:fman-demo-online'), Pause(0.5),
		PressKey('Escape'), Pause(0.5),
		PressKey('Ctrl+P'), Pause(1.6), PressKey('Ctrl+A'),
		TypeText('\\\\'), Pause(0.8), PressKey('Ctrl+A'),
		ObserveNetworkDemo(CAPTURE_OVERVIEW_BACKSLASHES, 'path:network://'),
		PressKey('Return'), Pause(1.5),
		PressKey('Ctrl+P'), Pause(1.6), PressKey('Ctrl+A'),
		TypeText('//'), Pause(0.8), PressKey('Ctrl+A'),
		ObserveNetworkDemo(CAPTURE_OVERVIEW_SLASHES, 'path:network://'),
		PressKey('Return'), Pause(1.5),
		PressKey('Ctrl+P'), Pause(1.6), PressKey('Ctrl+A'),
		TypeText('\\\\fman-demo-online'), Pause(1),
		ObserveNetworkDemo(CAPTURE_SELECTED_SERVER, 'search:fman-demo-online'),
		PressKey('Return'), Pause(2),
		ObserveNetworkDemo(CAPTURE_SELECTED_SERVER_SHARES, 'listing:Projects,Public'),
		Command('\\\\fman-demo-online\\Projects'), Pause(2),
		ObserveNetworkDemo(CAPTURE_REMEMBERED_SHARE, 'listing:Brief.txt,Roadmap.txt'),
		PressKey('Ctrl+P'), Pause(1.6), PressKey('Ctrl+A'),
		TypeText('\\\\fman-demo-offline'), Pause(0.8), PressKey('Return'),
		Pause(1),
		ObserveNetworkDemo(CAPTURE_UNREACHABLE_ALERT, 'alert:fman-demo-offline'),
		PressKey('Return'), Pause(1), PressKey('Ctrl+P'), Pause(1.6),
		TypeText('\\\\fman-demo-offline'), Pause(0.8),
		ObserveNetworkDemo(CAPTURE_HISTORY_RETAINED, 'search:fman-demo-offline'),
		CleanupNetworkDemo(),
	),
)

GOTO_NETWORK_CLIPS = {DEMO_ID: GOTO_NETWORK_CLIP}
