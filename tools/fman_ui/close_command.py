"""Select and close driver sessions, including already-removed targets."""

from pathlib import Path
import time

from session_cleanup import CleanupMode, SessionCleanup
from session_reaper import close_session_result
from session_select import is_session_id, select_session

ALREADY_REMOVED_MESSAGE = 'Session directory already removed; cleanup complete.'


def close_command(root: Path, session_id: str | None) -> SessionCleanup:
	if session_id is not None:
		if not is_session_id(session_id):
			raise RuntimeError('Invalid session id %r.' % session_id)
		return close_session_result(root / session_id, CleanupMode.NAMED)
	# The pointer only chooses the target here. Its metadata and session.json
	# are consulted for cleanup ownership after taking that target's lock.
	session = select_session(root, None, time.time())
	profile = session.get('profile')
	if not isinstance(profile, str) or not profile:
		raise ValueError('Invalid fman UI session metadata.')
	target_id = session.get('session_id')
	target = root / target_id if is_session_id(target_id) else Path(profile).parent
	if target.parent.resolve() != root.resolve():
		raise ValueError('Session metadata points outside the fman UI session root.')
	return close_session_result(target, CleanupMode.CURRENT)
