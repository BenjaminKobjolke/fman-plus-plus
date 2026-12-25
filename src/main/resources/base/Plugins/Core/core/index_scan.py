"""Shared background scan of a growing index, without any fman imports."""
from collections.abc import Callable
from core.file_mention_index import FileMentionIndex, \
	REFRESH_INTERVAL_SECONDS
from threading import Event, Lock, Thread
from time import monotonic

CATCH_UP_SECONDS = 0.05


class IndexScan:
	"""Run each latest query against entries as the index discovers them."""
	def __init__(
		self, index: FileMentionIndex, delay_seconds: float = 0
	) -> None:
		self._index = index
		self._delay_seconds = delay_seconds
		self._lock = Lock()
		self._generation = 0
		self._key = None
		self._done = True
		self._wake = Event()
		self._stop = Event()
		self._refresh = None
		self._last_refresh = 0
		self._thread = Thread(target=self._run, daemon=True)
		self._thread.start()
	def search(self, query: str) -> None:
		key = self._parse(query)
		with self._lock:
			if key == self._key:
				return
			self._key = key
			self._generation += 1
			self._reset()
			self._done = key is None
		self._wake.set()
	def snapshot(self) -> list:
		with self._lock:
			return list(self._hits)
	@property
	def done(self) -> bool:
		"""Whether the latest query's scan has finished."""
		return self._done
	def set_refresh(self, fn: Callable[[], None]) -> None:
		self._refresh = fn
	def stop(self) -> None:
		self._stop.set()
		self._wake.set()
	def _run(self):
		# The first query fills the popup that just opened: nothing to wait for.
		delay_seconds = 0
		while True:
			self._wake.wait()
			self._wake.clear()
			# Each query, and stop(), sets _wake and so ends the current wait.
			while not self._stop.is_set() and self._wake.wait(delay_seconds):
				self._wake.clear()
			if self._stop.is_set():
				return
			delay_seconds = self._delay_seconds
			with self._lock:
				generation, key = self._generation, self._key
			if key is not None:
				self._scan(generation, key)
	def _scan(self, generation, key):
		position = 0
		version = getattr(self._index, 'version', 0)
		while True:
			current_version = getattr(self._index, 'version', 0)
			if current_version != version:
				with self._lock:
					if generation != self._generation:
						return
					self._reset()
				position = 0
				version = current_version
			walk_done = self._index.done
			entries = self._index.snapshot()
			for entry in entries[position:]:
				if self._is_stale(generation):
					return
				if not self._scan_entry(generation, entry, key):
					return
			position = len(entries)
			if walk_done:
				break
			if self._stop.wait(CATCH_UP_SECONDS):
				return
		with self._lock:
			if generation == self._generation:
				self._done = True
		self._notify(force=True)
	def _is_stale(self, generation):
		return self._stop.is_set() or generation != self._generation
	def _notify(self, force=False):
		now = monotonic()
		if not force and now - self._last_refresh < REFRESH_INTERVAL_SECONDS:
			return
		self._last_refresh = now
		if self._refresh is not None:
			self._refresh()
	def _parse(self, query):
		raise NotImplementedError
	def _scan_entry(self, generation, entry, key):
		raise NotImplementedError
	def _reset(self):
		raise NotImplementedError
