"""
The tabs of one pane, without Qt: which folders are open, which tab is active
and which tabs were closed recently. A tab is a saved state (folder, file under
cursor, selection), not a second file list, so a pane still shows one folder.
"""
from collections import deque
from dataclasses import dataclass, replace
from typing import Optional

CLOSED_TABS_LIMIT = 10
TABS_KEY = 'tabs'
ACTIVE_TAB_KEY = 'active_tab'
TAB_NAMES_KEY = 'tab_names'

@dataclass(frozen=True)
class TabState:
	location: str
	file_under_cursor: Optional[str] = None
	selected_files: tuple[str, ...] = ()
	name: Optional[str] = None

@dataclass(frozen=True)
class _ClosedTab:
	index: int
	state: TabState

class PaneTabs:
	def __init__(self, first: TabState):
		self._tabs = [first]
		self._active_index = 0
		self._closed = deque(maxlen=CLOSED_TABS_LIMIT)
	@property
	def tabs(self) -> tuple[TabState, ...]:
		return tuple(self._tabs)
	@property
	def active_index(self) -> int:
		return self._active_index
	@property
	def active(self) -> TabState:
		return self._tabs[self._active_index]
	@property
	def count(self) -> int:
		return len(self._tabs)
	@property
	def has_closed(self) -> bool:
		return bool(self._closed)
	@property
	def last_closed(self) -> Optional[_ClosedTab]:
		return self._closed[-1] if self._closed else None
	def open_after_active(self, state: TabState) -> None:
		self._active_index += 1
		self._tabs.insert(self._active_index, state)
	def close(self, index: int) -> bool:
		if self.count == 1:
			return False
		self._check_index(index)
		self._closed.append(_ClosedTab(index, self._tabs.pop(index)))
		if index < self._active_index or self._active_index == self.count:
			self._active_index -= 1
		return True
	def reopen(self) -> bool:
		if not self._closed:
			return False
		closed = self._closed.pop()
		self._active_index = min(closed.index, self.count)
		self._tabs.insert(self._active_index, closed.state)
		return True
	def activate(self, index: int) -> None:
		self._check_index(index)
		self._active_index = index
	def step(self, delta: int) -> None:
		self._active_index = (self._active_index + delta) % self.count
	def set_active_state(self, state: TabState) -> None:
		self._tabs[self._active_index] = state
	def set_active_location(self, location: str) -> None:
		if location != self.active.location:
			self.set_active_state(TabState(location, name=self.active.name))
	def rename(self, index: int, name: Optional[str]) -> None:
		self._check_index(index)
		name = name.strip() if name else None
		self._tabs[index] = replace(self._tabs[index], name=name or None)
	def to_settings(self) -> list[str]:
		return [tab.location for tab in self._tabs]
	@classmethod
	def from_settings(
		cls, locations: object, active_index: object, current_location: str,
		names: object = None
	) -> 'PaneTabs':
		"""
		Restores the saved tabs. The active tab gets current_location, which
		already holds the command line path or the fallback for a missing
		folder. Any malformed data gives one tab at current_location.
		"""
		result = cls(TabState(current_location))
		if not valid_tab_settings(locations, active_index):
			return result
		if not _valid_names(names, len(locations)):
			names = [None] * len(locations)
		result._tabs = [
			TabState(location, name=name or None)
			for location, name in zip(locations, names)
		]
		result._active_index = active_index
		result.set_active_location(current_location)
		return result
	def _check_index(self, index: int) -> None:
		if not 0 <= index < self.count:
			raise IndexError('No tab at index %r' % index)

def tab_settings(tabs: PaneTabs, active_location: str) -> dict:
	"""
	The session settings of tabs. active_location wins for the active tab, so
	the saved tab always matches the pane's saved 'location'.
	"""
	locations = tabs.to_settings()
	locations[tabs.active_index] = active_location
	return {
		TABS_KEY: locations,
		TAB_NAMES_KEY: [tab.name for tab in tabs.tabs],
		ACTIVE_TAB_KEY: tabs.active_index
	}

def _valid_names(names: object, count: int) -> bool:
	return isinstance(names, list) and len(names) == count \
		and all(name is None or isinstance(name, str) for name in names)

def valid_tab_settings(locations: object, active_index: object) -> bool:
	return isinstance(locations, list) and bool(locations) \
		and all(isinstance(location, str) for location in locations) \
		and type(active_index) is int \
		and 0 <= active_index < len(locations)
