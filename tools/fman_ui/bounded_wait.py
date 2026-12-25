"""Polling with one absolute deadline per phase of a driver check."""

from dataclasses import dataclass
import time
from typing import Callable, TypeVar

T = TypeVar('T')
POLL_SECONDS = .05


@dataclass(frozen=True)
class Timing:
	phase_seconds: float
	clock: Callable[[], float] = time.monotonic
	sleep: Callable[[float], None] = time.sleep

	def phase(self) -> 'Phase':
		return Phase(self)


class Phase:
	def __init__(self, timing: Timing) -> None:
		self._timing = timing
		self._deadline = timing.clock() + timing.phase_seconds

	def remaining(self) -> float:
		return max(0, self._deadline - self._timing.clock())

	def poll(self, read: Callable[[], T | None]) -> T | None:
		"""Return the first result of read that is not None, or None in the end."""
		while self.remaining():
			result = read()
			if result is not None:
				return result
			self._timing.sleep(min(POLL_SECONDS, self.remaining()))
		return None

	def wait_until(self, condition: Callable[[], bool]) -> bool:
		return self.poll(lambda: True if condition() else None) is not None
