"""Choose the fman UI session a driver command talks to.

Parallel runs share one TEMP, so `current.json` names whichever session was
launched last. A command picks its own session by id, and without an id it
uses `current.json` only while that is the only live session. `current.json`
is only rewritten or removed by the session it names.
"""

import json
from pathlib import Path

from atomic_files import write_json_atomic
import re

from session_reaper import SESSION_FILE, is_stale

CURRENT_FILE = 'current.json'
_SESSION_ID = re.compile('[0-9a-f]{32}')


def select_session(root: Path, session_id: str | None, now: float) -> dict:
	if session_id is not None:
		return _read_named(root, session_id)
	current = json.loads((root / CURRENT_FILE).read_text(encoding='utf-8'))
	current_id = current.get('session_id')
	others = [live for live in _live_ids(root, now) if live != current_id]
	if others:
		raise RuntimeError(
			'Several fman UI sessions are running (%s); pass --session '
			'<session_id> from your launch result.'
			% ', '.join(sorted([str(current_id)] + others)))
	return current


def refresh_current(current_path: Path, session: dict) -> None:
	if _names_session(current_path, session):
		write_json_atomic(Path(current_path), session)


def clear_current(current_path: Path, session: dict) -> None:
	if _names_session(current_path, session):
		Path(current_path).unlink(missing_ok=True)


def _read_named(root: Path, session_id: str) -> dict:
	if not _SESSION_ID.fullmatch(session_id):
		raise RuntimeError('Invalid session id %r.' % session_id)
	try:
		text = (root / session_id / SESSION_FILE).read_text(encoding='utf-8')
	except FileNotFoundError:
		raise RuntimeError(
			'No fman UI session %s; it was closed or reaped.' % session_id) \
			from None
	return json.loads(text)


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


def _names_session(current_path: Path, session: dict) -> bool:
	try:
		current = json.loads(Path(current_path).read_text(encoding='utf-8'))
	except (OSError, ValueError):
		return False
	return current.get('session_id') == session.get('session_id')
