"""Select authoritative metadata and hold ownership until cleanup is published."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto
import json
from pathlib import Path

from session_cleanup_lock import LOCK_WAIT_SECONDS, lock_cleanup_path
from session_folder import (
	is_linked_session_folder, session_folder_missing, validate_session_metadata,
)


SESSION_FILE = 'session.json'


class CleanupMode(Enum):
	"""Distinguish named and current CLI closes from automatic or internal cleanup."""

	INTERNAL = auto()
	NAMED = auto()
	CURRENT = auto()


@dataclass(frozen=True)
class SessionCleanup:
	"""Outcome of a cleanup attempt or stale-session check."""

	removed_entries: int = 0
	already_removed: bool = False
	fresh: bool = False


def cleanup_target(
	session_root: Path, clean: Callable[[Path, dict], int], *,
	mode: CleanupMode, stale: Callable[[Path], bool] | None = None,
) -> SessionCleanup:
	"""Hold one session lock across selection, workers and pointer cleanup."""
	# session_select uses the reaper's staleness check for ordinary commands.
	from session_select import CURRENT_FILE, clear_current, matching_current

	wait = 0 if stale is not None else LOCK_WAIT_SECONDS
	with lock_cleanup_path(session_root, wait) as session_root:
		if is_linked_session_folder(session_root):
			raise ValueError('Cannot clean up a linked fman UI session directory.')
		current_path = session_root.parent / CURRENT_FILE
		absent = session_folder_missing(session_root)
		if absent:
			current = matching_current(current_path, session_root.name)
			if current is None:
				return SessionCleanup(already_removed=True)
			session = current if mode is CleanupMode.CURRENT else {}
		else:
			if stale is not None and not stale(session_root):
				return SessionCleanup(fresh=True)
			session = _session_for_cleanup(session_root, mode)
		validate_session_metadata(session_root, session)
		removed = clean(session_root, session)
		clear_current(current_path, session_root.name)
		return SessionCleanup(removed, absent)


def _session_for_cleanup(session_root: Path, mode: CleanupMode) -> dict:
	from session_select import MissingSessionMetadata

	path = session_root / SESSION_FILE
	if mode is CleanupMode.INTERNAL and session_folder_missing(path):
		return {}
	try:
		session = _read_session_metadata(path)
	except FileNotFoundError:
		if session_folder_missing(session_root):
			return {}
		if mode is CleanupMode.NAMED:
			raise MissingSessionMetadata(session_root.name) from None
		raise
	if mode is not CleanupMode.INTERNAL and not session.get('profile'):
		raise ValueError('Invalid fman UI session metadata.')
	return session


def _read_session_metadata(session_file: Path) -> dict:
	try:
		session = json.loads(session_file.read_text(encoding='utf-8'))
	except json.JSONDecodeError as error:
		raise RuntimeError('Could not read session metadata %s: %s' % (
			session_file, error)) from error
	if not isinstance(session, dict):
		raise ValueError('Invalid fman UI session metadata.')
	return session
