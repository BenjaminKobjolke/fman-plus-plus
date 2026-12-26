"""Validate and remove the private directory of one driver session."""

import os
from pathlib import Path
import shutil
import stat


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
	def on_remove_error(function, path, error):
		if function not in (os.unlink, os.rmdir) or not isinstance(
				error, PermissionError):
			raise error
		mode = os.lstat(path).st_mode | stat.S_IWRITE
		os.chmod(path, mode, follow_symlinks=False)
		function(path)

	try:
		shutil.rmtree(session_root, onexc=on_remove_error)
	except FileNotFoundError:
		if not session_folder_missing(session_root):
			raise
