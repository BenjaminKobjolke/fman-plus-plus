"""Choose the fman UI session a driver command talks to.

Parallel runs share one TEMP, so `current.json` names whichever session was
launched last. A command picks its own session by id, and without an id it
uses `current.json` only while that is the only live session. `current.json`
is only rewritten or removed by the session it names.
"""

import json
import os
from pathlib import Path
import re
import tempfile
from typing import TypeGuard

from atomic_files import write_json_atomic
from session_cleanup_lock import lock_cleanup_path
from session_reaper import SESSION_FILE, is_stale

CURRENT_FILE = 'current.json'
_SESSION_ID = re.compile('[0-9a-f]{32}')


class MissingSessionMetadata(RuntimeError):
	"""The metadata path for a validated session id was missing."""

	def __init__(self, session_id: str) -> None:
		self.session_id = session_id
		super().__init__('No fman UI session %s; it was closed or reaped.' % session_id)


def is_session_id(session_id: object) -> TypeGuard[str]:
	return (isinstance(session_id, str)
		and _SESSION_ID.fullmatch(session_id) is not None)


def driver_sessions_root() -> Path:
	# Resolved, so session paths match the canonical folders fman reports.
	return (Path(os.environ.get('TEMP') or tempfile.gettempdir()) / 'fman-ui').resolve()


def select_session(root: Path, session_id: str | None, now: float) -> dict:
	if session_id is not None:
		return _read_named(root, session_id)
	current = json.loads((root / CURRENT_FILE).read_text(encoding='utf-8'))
	if not isinstance(current, dict):
		raise ValueError('Invalid fman UI current session metadata.')
	current_id = current.get('session_id')
	others = [live for live in _live_ids(root, now) if live != current_id]
	if others:
		raise RuntimeError(
			'Several fman UI sessions are running (%s); pass --session '
			'<session_id> from your launch result.'
			% ', '.join(sorted([str(current_id)] + others)))
	return current


def publish_current(current_path: Path, session: dict) -> None:
	with lock_cleanup_path(current_path):
		write_json_atomic(current_path, session)


def refresh_current(current_path: Path, session: dict) -> None:
	session_id = _pointer_id(current_path, session)
	with lock_cleanup_path(current_path):
		if matching_current(current_path, session_id) is not None:
			write_json_atomic(current_path, session)


def clear_current(current_path: Path, session_id: str) -> None:
	# Serialize the match and unlink with publication by other sessions.
	with lock_cleanup_path(current_path):
		if matching_current(current_path, session_id) is not None:
			current_path.unlink(missing_ok=True)


def _read_named(root: Path, session_id: str) -> dict:
	if not is_session_id(session_id):
		raise RuntimeError('Invalid session id %r.' % session_id)
	try:
		text = (root / session_id / SESSION_FILE).read_text(encoding='utf-8')
	except FileNotFoundError:
		raise MissingSessionMetadata(session_id) from None
	session = json.loads(text)
	if not isinstance(session, dict):
		raise ValueError('Invalid fman UI session metadata.')
	return session


def _live_ids(root: Path, now: float) -> list[str]:
	live = []
	for session_root in root.iterdir():
		if not (session_root / SESSION_FILE).is_file():
			continue
		try:
			if not is_stale(session_root, now):
				live.append(session_root.name)
		except (OSError, ValueError):
			continue
	return live


def matching_current(current_path: Path, session_id: str | None) -> dict | None:
	if session_id is None:
		return None
	try:
		current = json.loads(current_path.read_text(encoding='utf-8'))
	except (FileNotFoundError, ValueError):
		return None
	if isinstance(current, dict) and _pointer_id(current_path, current) == session_id:
		return current
	return None


def _pointer_id(current_path: Path, session: dict) -> str | None:
	if (session_id := session.get('session_id')) is not None:
		return session_id if isinstance(session_id, str) else None
	profile = session.get('profile')
	if isinstance(profile, str) and profile:
		target = Path(profile).parent
		if target.parent == current_path.parent:
			return target.name
	return None
