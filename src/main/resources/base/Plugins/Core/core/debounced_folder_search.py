"""Debounce folder lookups and refresh the dialog when results are ready."""

from threading import Lock, Timer
from typing import Callable, Dict, Iterable, List, Optional, Protocol


DELAY_SECONDS = 0.1
MAX_CACHE_ENTRIES = 200


class TimerHandle(Protocol):
	def cancel(self) -> None: ...


FindFolders = Callable[[str], Iterable[str]]
StartTimer = Callable[[float, Callable[[], None]], TimerHandle]


def _start_timer(delay: float, fn: Callable[[], None]) -> TimerHandle:
	timer = Timer(delay, fn)
	timer.daemon = True
	timer.start()
	return timer


class DebouncedFolderSearch:
	def __init__(
		self,
		find_folders: FindFolders,
		delay: float = DELAY_SECONDS,
		start_timer: Optional[StartTimer] = None,
	) -> None:
		self._find_folders = find_folders
		self._delay = delay
		self._start_timer = start_timer or _start_timer
		self._cache: Dict[str, List[str]] = {}
		self._lock = Lock()
		self._pending_timer: Optional[TimerHandle] = None
		self._refresh: Optional[Callable[[], None]] = None

	def set_refresh(self, fn: Callable[[], None]) -> None:
		with self._lock:
			self._refresh = fn

	def __call__(self, query: str) -> Optional[List[str]]:
		with self._lock:
			if query in self._cache:
				return list(self._cache[query])
			if self._pending_timer is not None:
				self._pending_timer.cancel()

			self._pending_timer = self._start_timer(
				self._delay, lambda: self._lookup(query)
			)
			return None

	def _lookup(self, query: str) -> None:
		try:
			result = list(self._find_folders(query))
		except Exception:
			result = []

		with self._lock:
			if len(self._cache) >= MAX_CACHE_ENTRIES:
				self._cache.clear()
			self._cache[query] = result
			refresh = self._refresh
		if refresh is not None:
			refresh()
