"""Identity and monotonic timing for the current status message."""

from dataclasses import dataclass
from time import monotonic
from typing import Callable, Optional


@dataclass(frozen=True)
class StatusMessageSnapshot:
	message_id: int
	message_text: Optional[str]
	shown_at_ms: Optional[int]
	sampled_at_ms: int
	current_text: str
	active: bool
	visible: bool


class StatusMessageState:
	"""Keep the last explicit message identity and sample live display state."""

	def __init__(self, clock: Callable[[], float] = monotonic) -> None:
		self._clock = clock
		self._message_id = 0
		self._message_text: Optional[str] = None
		self._shown_at_ms: Optional[int] = None

	def show(self, text: str) -> None:
		self._message_id += 1
		self._message_text = text
		self._shown_at_ms = int(self._clock() * 1000)

	def snapshot(
		self, current_text: str, active: bool, display_visible: bool
	) -> StatusMessageSnapshot:
		visible = (
			active and self._message_text is not None and
			current_text == self._message_text and display_visible
		)
		return StatusMessageSnapshot(
			message_id=self._message_id,
			message_text=self._message_text,
			shown_at_ms=self._shown_at_ms,
			sampled_at_ms=int(self._clock() * 1000),
			current_text=current_text,
			active=active,
			visible=visible,
		)
