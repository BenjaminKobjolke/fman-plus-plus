"""Select and close driver sessions, including already-removed targets."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import time

from session_folder import (
	is_linked_session_folder, session_folder_missing, validate_session_metadata,
)
from session_reaper import close_session
from session_select import (
	CURRENT_FILE, MissingSessionMetadata, clear_current, is_session_id, select_session,
)

ALREADY_REMOVED_MESSAGE = 'Session directory already removed; cleanup complete.'


@dataclass(frozen=True)
class CloseResult:
	"""The cleanup count and optional confirmation for an absent target."""

	removed_entries: int
	message: str | None = None


def close_command(root: Path, session_id: str | None,
		close_selected: Callable[[dict], int]) -> CloseResult:
	try:
		session = select_session(root, session_id, time.time())
	except MissingSessionMetadata as error:
		if not session_folder_missing(root / error.session_id):
			raise
		return _close_absent(root, error.session_id)
	profile = session.get('profile')
	if not isinstance(profile, str) or not profile:
		raise ValueError('Invalid fman UI session metadata.')
	target_id = session_id if session_id is not None else session.get('session_id')
	target = root / target_id if is_session_id(target_id) else Path(profile).parent
	if target.parent.resolve() != root.resolve():
		raise ValueError('Session metadata points outside the fman UI session root.')
	if is_linked_session_folder(target):
		raise ValueError('Cannot clean up a linked fman UI session directory.')
	validate_session_metadata(target, session)
	message = None
	if is_session_id(target_id):
		session.setdefault('session_id', target_id)
		if session_folder_missing(target):
			message = ALREADY_REMOVED_MESSAGE
	return CloseResult(close_selected(session), message)


def _close_absent(root: Path, session_id: str) -> CloseResult:
	removed = close_session(root / session_id)
	clear_current(root / CURRENT_FILE, {'session_id': session_id})
	return CloseResult(removed, ALREADY_REMOVED_MESSAGE)
