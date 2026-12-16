"""Immutable public readout of the pane terminal's visible screen."""
from dataclasses import dataclass

_MAX_SNAPSHOT_TEXT_BYTES = 64 * 1024


@dataclass(frozen=True)
class TerminalSnapshot:
	"""Describe the current shell and the text currently visible in its pane."""

	shell_pid: int
	cwd: str | None
	columns: int
	lines: int
	cursor_column: int
	cursor_row: int
	rows: tuple[str, ...]
	truncated: bool


def limit_snapshot_rows(rows: tuple[str, ...]) -> tuple[tuple[str, ...], bool]:
	"""Cap visible screen text at a UTF-8 boundary without merging its rows."""
	limited = []
	used = 0
	for row in rows:
		separator_size = 1 if limited else 0
		encoded = row.encode('utf-8')
		available = _MAX_SNAPSHOT_TEXT_BYTES - used - separator_size
		if available <= 0:
			return tuple(limited), True
		if len(encoded) > available:
			limited.append(encoded[:available].decode('utf-8', errors='ignore'))
			return tuple(limited), True
		limited.append(row)
		used += separator_size + len(encoded)
	return tuple(limited), len(limited) < len(rows)
