"""Create and safely remove a drive-letter alias for one UI session."""

from collections.abc import Callable
import ctypes
from dataclasses import dataclass
import ntpath
import os
from pathlib import Path
import subprocess
from time import monotonic

from cleanup_stages import (
	DEFAULT_CLEANUP_LIMITS, CleanupLimits, CleanupStage, CleanupStageError,
)


DRIVE_LETTERS = tuple(
	'%s:' % chr(letter) for letter in range(ord('Z'), ord('C') - 1, -1))
_SubstRunner = Callable[..., subprocess.CompletedProcess[bytes]]


@dataclass(frozen=True)
class MappedDrive:
	letter: str
	path: Path


def _logical_drives_mask():
	if os.name != 'nt':
		raise RuntimeError('Mapped-drive fixtures are supported on Windows only.')
	mask = ctypes.windll.kernel32.GetLogicalDrives()
	if not mask:
		raise OSError('Could not inspect Windows drive letters.')
	return mask


def _query_dos_device(letter):
	if os.name != 'nt':
		return None
	buffer = ctypes.create_unicode_buffer(32768)
	length = ctypes.windll.kernel32.QueryDosDeviceW(
		letter, buffer, len(buffer))
	return buffer.value if length else None


def _target_path(target):
	if target is None:
		return None
	if target.startswith('\\??\\'):
		target = target[4:]
	return ntpath.normcase(ntpath.normpath(target)).rstrip('\\')


def _path_key(path):
	return ntpath.normcase(ntpath.normpath(os.fspath(path))).rstrip('\\')


def map_drive(path, run=None):
	"""Map an unused drive letter to ``path`` and return its ownership data."""
	if os.name != 'nt':
		raise RuntimeError('Mapped-drive fixtures are supported on Windows only.')
	path = Path(path).resolve()
	mask = _logical_drives_mask()
	if run is None:
		run = subprocess.run
	for letter in DRIVE_LETTERS:
		index = ord(letter[0].upper()) - ord('A')
		if mask & (1 << index):
			continue
		result = run(
			['subst', letter, str(path)], check=False,
			capture_output=True, text=True,
		)
		if result.returncode == 0:
			return MappedDrive(letter, path)
	raise RuntimeError('No unused drive letter is available for the mapped fixture.')


def unmap_drive(mapping: MappedDrive | None, run: _SubstRunner | None = None, *,
		limits: CleanupLimits = DEFAULT_CLEANUP_LIMITS) -> bool:
	"""Remove a mapping only while the letter still targets this session path."""
	if mapping is None or os.name != 'nt':
		return False
	if run is None:
		run = subprocess.run
	current_target = _target_path(_query_dos_device(mapping.letter))
	if current_target != _path_key(mapping.path):
		return False
	started = monotonic()
	try:
		result = run(
			['subst', mapping.letter, '/d'], check=False,
			stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
			timeout=limits.drive_unmap_seconds,
		)
	except subprocess.TimeoutExpired as error:
		raise CleanupStageError.since(CleanupStage.DRIVE_UNMAP, started,
			'timed out') from error
	if result.returncode == 0:
		return True
	if _target_path(_query_dos_device(mapping.letter)) == current_target:
		raise CleanupStageError.since(CleanupStage.DRIVE_UNMAP, started,
			f'failed (exit code {result.returncode})')
	return False


def unmap_session_drive(session: dict, run: _SubstRunner | None = None, *,
		limits: CleanupLimits = DEFAULT_CLEANUP_LIMITS) -> bool:
	value = session.get('mapped_drive')
	if not isinstance(value, dict):
		return False
	letter, path = value.get('letter'), value.get('path')
	if not isinstance(letter, str) or not isinstance(path, str):
		return False
	return unmap_drive(MappedDrive(letter, Path(path)), run=run, limits=limits)
