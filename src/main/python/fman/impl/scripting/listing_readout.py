"""Compact, consistent readout of one pane's visible file listing."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ListingReadout:
	path: str
	row_count: int
	samples: tuple[str, ...]
