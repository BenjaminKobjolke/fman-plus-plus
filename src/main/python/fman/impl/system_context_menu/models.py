"""What fman and the context menu helper process tell each other."""

from dataclasses import dataclass
from enum import Enum, Flag
from fman.impl.context_menu_entries import SEPARATOR_CAPTION as SEPARATOR_CAPTION, \
	Submenu
from typing import Optional, Tuple, Union

class Modifiers(Flag):
	NONE = 0
	SHIFT = 1
	CONTROL = 2

class TargetKind(Enum):
	ITEMS = 'items'
	BACKGROUND = 'background'

@dataclass(frozen=True)
class ShellTarget:
	"""Native paths with one common parent, or the one directory clicked in."""
	kind: TargetKind
	paths: Tuple[str, ...]

@dataclass(frozen=True)
class MenuSource:
	"""The originating view when the menu was requested, as fman URLs."""
	directory: str
	selected: Tuple[str, ...]
	clicked: Optional[str]
	cursor: Optional[str]
	by_keyboard: bool
	# In physical pixels; negative left of the main screen.
	position: Tuple[int, int]
	modifiers: Modifiers

@dataclass(frozen=True)
class MenuEntry:
	caption: str
	shortcut: str
	# None for separators.
	action_id: Optional[int]

NativeMenuEntry = MenuEntry | Submenu[MenuEntry]

@dataclass(frozen=True)
class MenuRequest:
	target: ShellTarget
	entries: Tuple[NativeMenuEntry, ...]
	position: Tuple[int, int]
	modifiers: Modifiers

class Activity(Enum):
	"""Whether the helper waits for the user or for code that may hang."""
	IDLE = 'idle'
	BUSY = 'busy'

class FailureStage(Enum):
	STARTUP = 'startup'
	MENU = 'menu'
	INVOCATION = 'invocation'
	# After the result was sent.
	CLEANUP = 'cleanup'

@dataclass(frozen=True)
class MenuCancelled:
	pass

@dataclass(frozen=True)
class ActionSelected:
	action_id: int

@dataclass(frozen=True)
class ShellInvoked:
	pass

@dataclass(frozen=True)
class MenuFailed:
	stage: FailureStage
	exit_code: Optional[int] = None
	timed_out: bool = False
	@property
	def is_crash(self) -> bool:
		# Windows ends crashed processes with codes that are negative in Qt.
		return self.exit_code is not None and self.exit_code < 0
	@property
	def allows_ordinary_menu(self) -> bool:
		"""False when an action may have started, which must not run twice."""
		return self.stage in (FailureStage.STARTUP, FailureStage.MENU)

MenuResult = Union[MenuCancelled, ActionSelected, ShellInvoked, MenuFailed]
