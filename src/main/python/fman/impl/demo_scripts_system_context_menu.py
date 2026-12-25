"""The step and the stills that show the optional Windows context menu."""

from automated_screenshot_connector import DemoScript, Pause
from dataclasses import dataclass
from enum import Enum
from typing import Tuple

class WindowsMenuStill(Enum):
	"""In the order in which they are recorded."""
	OFF = 'windows-menu-off'
	ROOT = 'windows-menu-root'
	EXPANDED = 'windows-menu-expanded'
	NESTED = 'windows-menu-nested'
	CANCELLED = 'windows-menu-cancelled'
	FOCUS_BEFORE = 'windows-menu-focus-before'
	FOCUS_AFTER = 'windows-menu-focus-after'
	OFF_AGAIN = 'windows-menu-off-again'

@dataclass(frozen=True)
class RecordWindowsMenu:
	"""Records all of them, except those that the desktop does not allow."""
	stills: Tuple[str, ...] = tuple(still.value for still in WindowsMenuStill)

DEMO_ID = 70
SYSTEM_CONTEXT_MENU_CLIPS = {
	DEMO_ID: DemoScript(
		id=DEMO_ID, name='visual-windows-context-menu',
		# The pause lets the panes load.
		steps=(Pause(2.0), RecordWindowsMenu())
	)
}
