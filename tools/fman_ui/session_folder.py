"""Validate and remove the private directory of one driver session."""

from collections.abc import Callable
from errno import EACCES
import os
from pathlib import Path
import shutil
import stat
from time import monotonic, sleep


_RETRY_SECONDS = 2
_RETRY_INTERVAL_SECONDS = 0.05
_WINDOWS_ACCESS_DENIED = 5
_WINDOWS_SHARING_VIOLATION = 32
_WINDOWS_LOCK_VIOLATION = 33
WINDOWS_SHARING_ERRORS = frozenset((
	_WINDOWS_SHARING_VIOLATION, _WINDOWS_LOCK_VIOLATION,
))
_WINDOWS_RETRY_ERRORS = WINDOWS_SHARING_ERRORS | {_WINDOWS_ACCESS_DENIED}
_RemoveEntry = Callable[[str], None]


def session_folder_missing(session_root: Path) -> bool:
	"""Check absence without treating an inaccessible root as missing."""
	try:
		session_root.lstat()
	except FileNotFoundError:
		return True
	return False


def is_linked_session_folder(session_root: Path) -> bool:
	return session_root.is_symlink() or session_root.is_junction()


def validate_session_metadata(session_root: Path, session: dict) -> None:
	if session.get('session_id', session_root.name) != session_root.name:
		raise ValueError('Session metadata names a different fman UI session.')
	if (profile := session.get('profile')) is not None and (
			not isinstance(profile, str) or not profile
			or Path(profile).parent.resolve() != session_root.resolve()):
		raise ValueError('Session metadata points outside its fman UI session.')


def remove_session_folder(session_root: Path) -> None:
	"""Remove the session with a single retry window for Windows file locks."""
	session_root = session_root.parent.resolve() / session_root.name
	retry_until = None

	def on_remove_error(function: _RemoveEntry, path: str,
			error: BaseException) -> None:
		nonlocal retry_until
		if function not in (os.unlink, os.rmdir) or not isinstance(
				error, PermissionError):
			raise error
		if retry_until is None:
			retry_until = monotonic() + _RETRY_SECONDS
		_retry_removal(session_root, function, Path(path), error, retry_until)

	try:
		_check_removal_directory(session_root)
		shutil.rmtree(session_root, onexc=on_remove_error)
	except FileNotFoundError:
		if not session_folder_missing(session_root):
			raise


def _check_removal_directory(root: Path) -> None:
	if is_linked_session_folder(root):
		raise PermissionError(EACCES, 'Session directory became a link.')


def _removal_stat(root: Path, path: Path) -> os.stat_result:
	_check_removal_directory(root)
	if path != root and (not path.is_relative_to(root)
			or path.parent.resolve() != path.parent):
		raise PermissionError(EACCES, 'Removal path left the session directory.')
	info = path.lstat()
	if stat.S_ISLNK(info.st_mode) or (
			getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
		raise PermissionError(EACCES, 'Removal path became a link.')
	return info


def _retry_removal(root: Path, function: _RemoveEntry, path: Path,
		error: PermissionError, retry_until: float) -> None:
	corrected = False
	retrying = False
	while True:
		winerror = getattr(error, 'winerror', None)
		try:
			info = _removal_stat(root, path)
			read_only = not info.st_mode & stat.S_IWRITE
			if (read_only and not corrected
					and winerror in (None, _WINDOWS_ACCESS_DENIED)):
				os.chmod(path, info.st_mode | stat.S_IWRITE, follow_symlinks=False)
				corrected = True
			if corrected or retrying:
				function(str(path))
				return
		except FileNotFoundError:
			if session_folder_missing(path):
				return
			raise
		except PermissionError as retry_error:
			error = retry_error
			winerror = getattr(error, 'winerror', None)

		remaining = retry_until - monotonic()
		if os.name != 'nt' or winerror not in _WINDOWS_RETRY_ERRORS or remaining <= 0:
			raise error
		sleep(min(_RETRY_INTERVAL_SECONDS, remaining))
		if monotonic() >= retry_until:
			raise error
		retrying = True
