"""Compare clipboard text with the displayed path of a pane."""

from dataclasses import dataclass
from typing import Any

import fman.clipboard
import fman.url


@dataclass(frozen=True)
class ClipboardCheck:
	pane: int
	path: str
	expected_text: str
	matches: bool
	no_chosen_files: bool
	ok: bool


def check_clipboard(pane: Any, pane_index: int,
		forward_slashes: bool = False) -> ClipboardCheck:
	path = pane.get_path()
	if not isinstance(path, str) or not path:
		raise ValueError('The selected pane has no pane path.')
	expected_text = fman.url.as_human_readable(path)
	if forward_slashes:
		expected_text = expected_text.replace('\\', '/')
	no_chosen_files = not pane.get_chosen_files()
	matches = fman.clipboard.get_text() == expected_text
	return ClipboardCheck(
		pane_index, path, expected_text, matches, no_chosen_files,
		matches and no_chosen_files)
