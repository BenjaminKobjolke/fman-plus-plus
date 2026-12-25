"""Find and navigate only the native menus that the recorded fman opened.

The methods of RecordedMenus are generators, because the menu's events are
handled by the Qt loop that also runs the recording: call next() from a timer.
"""

from dataclasses import dataclass
from enum import Enum, auto
from time import monotonic
from typing import Callable, Generator, Optional, Protocol, Sequence, Set, \
	TypeVar

# A slow extension may take up to five seconds for each of its calls.
TIMEOUT_SECONDS = 20

_T = TypeVar('_T')
Steps = Generator[None, None, _T]

class MenuObservation(Enum):
	"""Why a native menu could not be recorded."""
	OWNER_MISSING = 'the recorded fman opened no native menu'
	OWNER_AMBIGUOUS = 'the recorded fman opened several native menus'
	OWNER_GONE = 'the helper closed its window'
	OWNER_REPLACED = 'the window handle now belongs to something else'
	OWNER_FOREIGN = 'the menu does not belong to the recorded fman'
	MENU_MISSING = 'the menu did not open or was closed'
	MENU_UNRESPONSIVE = 'the helper does not respond'
	MENU_STILL_OPEN = 'the menu did not close'
	ENTRY_NOT_REACHED = 'the arrow keys did not reach the entry'
	WINDOWS_ENTRY_MISSING = 'there is no enabled Windows entry'
	WINDOWS_MENU_EMPTY = 'the Windows submenu has no enabled entry'
	NESTED_MENU_MISSING = 'no submenu of Windows has an enabled entry'
	CAPTURE_FAILED = 'Windows did not draw the menu'
	CAPTURE_EMPTY = 'the image of the menu shows nothing'
	CAPTURE_TIMED_OUT = 'the menu was not drawn in time'

class MenuObservationError(Exception):
	def __init__(self, observation: MenuObservation) -> None:
		super().__init__('%s: %s' % (observation.name, observation.value))
		self.observation = observation

def wait_for(
	find: Callable[[], Optional[_T]], create_error: Callable[[], Exception],
	timeout_seconds: float, clock: Callable[[], float] = monotonic
) -> Steps[_T]:
	"""The first result of find() that is not None."""
	deadline = clock() + timeout_seconds
	while True:
		result = find()
		if result is not None:
			return result
		if clock() >= deadline:
			raise create_error()
		yield

class MenuKey(Enum):
	"""No key that would choose an entry and so run a shell action."""
	DOWN = auto()
	RIGHT = auto()
	ESCAPE = auto()

@dataclass(frozen=True)
class MenuOwner:
	"""All of it, because Windows uses each number again."""
	process_id: int
	thread_id: int
	window: int

@dataclass(frozen=True)
class MenuPopup:
	menu: int
	window: int
	process_id: int
	thread_id: int

@dataclass(frozen=True)
class MenuItem:
	submenu: int = 0
	is_enabled: bool = True
	is_separator: bool = False
	is_highlighted: bool = False

class MenuWindows(Protocol):
	def owners(self) -> Sequence[MenuOwner]:
		"""The owner windows of all native menus, also of other programs."""
	def identify(self, window: int) -> Optional[MenuOwner]:
		"""None when the window is gone or not the owner of a menu."""
	def process_ids(self, root_pid: int) -> Set[int]:
		"""The process and its descendants."""
	def popups(self, thread_id: int) -> Optional[Sequence[MenuPopup]]:
		"""The visible menus. None when the thread is too busy to tell."""
	def items(self, menu: int) -> Sequence[MenuItem]: ...
	def press(self, thread_id: int, key: MenuKey) -> None: ...

class RecordedMenus:
	"""Create it before the menu opens, to tell that menu from older ones."""
	def __init__(
		self, windows: MenuWindows, root_pid: int,
		timeout_seconds: float = TIMEOUT_SECONDS,
		clock: Callable[[], float] = monotonic
	) -> None:
		self._windows = windows
		self._root_pid = root_pid
		self._timeout_seconds = timeout_seconds
		self._clock = clock
		self._older_owners = frozenset(windows.owners())
		self._is_responding = True
		self.owner: Optional[MenuOwner] = None
	def wait_for_root(self) -> Steps[MenuPopup]:
		yield from self.wait_for(
			self._find_owner, MenuObservation.OWNER_MISSING
		)
		return (yield from self._wait_for_popups(
			lambda popups: popups[0] if len(popups) == 1 else None,
			MenuObservation.MENU_MISSING
		))
	def open_windows_menu(self, root: MenuPopup) -> Steps[MenuPopup]:
		for position in self._get_submenus(root):
			child = yield from self._open_submenu(root, position)
			if not self._has_enabled_item(child):
				raise MenuObservationError(MenuObservation.WINDOWS_MENU_EMPTY)
			return child
		raise MenuObservationError(MenuObservation.WINDOWS_ENTRY_MISSING)
	def open_nested_menu(self, child: MenuPopup) -> Steps[MenuPopup]:
		"""Any, because each computer has other extensions and captions."""
		# Windows itself highlights a submenu's first entry, a bit later.
		yield from self._wait_for_highlight(child, None)
		for position in self._get_submenus(child):
			nested = yield from self._open_submenu(child, position)
			if self._has_enabled_item(nested):
				return nested
			yield from self._close_innermost(nested)
		raise MenuObservationError(MenuObservation.NESTED_MENU_MISSING)
	def dismiss(self) -> Steps[None]:
		"""Close all menus. Also for a menu that nobody waited for yet."""
		if not self._find_owner():
			return
		try:
			while True:
				popups = yield from self._wait_for_popups(
					lambda popups: popups, MenuObservation.MENU_UNRESPONSIVE
				)
				if not popups:
					return
				yield from self._close_innermost(popups[0])
		except MenuObservationError as error:
			if error.observation not in (
				MenuObservation.OWNER_GONE, MenuObservation.MENU_MISSING
			):
				raise
	def check_open(self, expected: Sequence[MenuPopup]) -> Steps[None]:
		"""Also checks that they still belong to the recorded fman."""
		popups = yield from self._wait_for_popups(
			lambda popups: popups, MenuObservation.MENU_UNRESPONSIVE
		)
		for popup in expected:
			_check_open(popup, popups)
	def wait_for(
		self, find: Callable[[], Optional[_T]], observation: MenuObservation
	) -> Steps[_T]:
		return (yield from wait_for(
			find, lambda: MenuObservationError(
				observation if self._is_responding
				else MenuObservation.MENU_UNRESPONSIVE
			), self._timeout_seconds, self._clock
		))
	def _find_owner(self) -> Optional[MenuOwner]:
		if self.owner is None:
			owners = [
				owner for owner in self._windows.owners()
				if owner not in self._older_owners
			]
			if owners:
				# Not looked up without need, because it lists all processes.
				process_ids = self._windows.process_ids(self._root_pid)
				owners = [o for o in owners if o.process_id in process_ids]
			if len(owners) > 1:
				raise MenuObservationError(MenuObservation.OWNER_AMBIGUOUS)
			if owners:
				self.owner, = owners
		return self.owner
	def _read_popups(self) -> Optional[Sequence[MenuPopup]]:
		owner = self.owner
		identity = self._windows.identify(owner.window)
		if identity is None:
			raise MenuObservationError(MenuObservation.OWNER_GONE)
		if identity != owner:
			raise MenuObservationError(MenuObservation.OWNER_REPLACED)
		popups = self._windows.popups(owner.thread_id)
		self._is_responding = popups is not None
		if popups is None:
			return None
		return [
			popup for popup in popups
			if (popup.process_id, popup.thread_id)
			== (owner.process_id, owner.thread_id)
		]
	def _wait_for_popups(
		self, find: Callable[[Sequence[MenuPopup]], Optional[_T]],
		observation: MenuObservation
	) -> Steps[_T]:
		def find_in_current() -> Optional[_T]:
			popups = self._read_popups()
			return None if popups is None else find(popups)
		return (yield from self.wait_for(find_in_current, observation))
	def _wait_for_highlight(
		self, popup: MenuPopup, previous: Optional[int]
	) -> Steps[int]:
		def find(popups: Sequence[MenuPopup]) -> Optional[int]:
			_check_open(popup, popups)
			position = self._get_highlighted(popup)
			# None while Windows moves on. Another key would then go too far.
			return None if position == previous else position
		return (yield from self._wait_for_popups(
			find, MenuObservation.ENTRY_NOT_REACHED
		))
	def _open_submenu(
		self, parent: MenuPopup, position: int
	) -> Steps[MenuPopup]:
		yield from self._highlight(parent, position)
		yield from self._press(MenuKey.RIGHT, parent)
		def find(popups: Sequence[MenuPopup]) -> Optional[MenuPopup]:
			_check_open(parent, popups)
			submenu = self._windows.items(parent.menu)[position].submenu
			return next((p for p in popups if p.menu == submenu), None)
		# Windows shows the popup after the extension has filled it.
		return (yield from self._wait_for_popups(
			find, MenuObservation.MENU_MISSING
		))
	def _highlight(self, popup: MenuPopup, position: int) -> Steps[None]:
		current = self._get_highlighted(popup)
		for _ in range(2 * len(self._windows.items(popup.menu))):
			if current == position:
				return
			yield from self._press(MenuKey.DOWN, popup)
			current = yield from self._wait_for_highlight(popup, current)
		raise MenuObservationError(MenuObservation.ENTRY_NOT_REACHED)
	def _close_innermost(self, popup: MenuPopup) -> Steps[None]:
		num_open = yield from self._press(MenuKey.ESCAPE, popup)
		yield from self._wait_for_popups(
			lambda popups: True if len(popups) < num_open else None,
			MenuObservation.MENU_STILL_OPEN
		)
	def _press(self, key: MenuKey, popup: MenuPopup) -> Steps[int]:
		"""Returns how many menus were open. popup must be one of them."""
		popups = yield from self._wait_for_popups(
			lambda popups: popups, MenuObservation.MENU_UNRESPONSIVE
		)
		_check_open(popup, popups)
		if self.owner.process_id \
			not in self._windows.process_ids(self._root_pid):
			raise MenuObservationError(MenuObservation.OWNER_FOREIGN)
		self._windows.press(self.owner.thread_id, key)
		return len(popups)
	def _get_submenus(self, popup: MenuPopup) -> Sequence[int]:
		return [
			i for i, item in enumerate(self._windows.items(popup.menu))
			if item.submenu and item.is_enabled
		]
	def _get_highlighted(self, popup: MenuPopup) -> Optional[int]:
		return next((
			i for i, item in enumerate(self._windows.items(popup.menu))
			if item.is_highlighted
		), None)
	def _has_enabled_item(self, popup: MenuPopup) -> bool:
		return any(
			item.is_enabled and not item.is_separator
			for item in self._windows.items(popup.menu)
		)

def _check_open(popup: MenuPopup, popups: Sequence[MenuPopup]) -> None:
	if popup not in popups:
		raise MenuObservationError(MenuObservation.MENU_MISSING)
