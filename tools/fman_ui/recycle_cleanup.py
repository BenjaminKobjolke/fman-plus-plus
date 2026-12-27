"""Remove only Recycle Bin entries created by a disposable UI session."""

from collections.abc import Callable
from enum import IntEnum
import ntpath
import os
from pathlib import Path
import sys


class RecycleOperation(IntEnum):
	ENUMERATE = 1
	REMOVE_ENTRY = 2


class RecycleCleanupError(RuntimeError):
	"""A Recycle Bin operation failed after possibly removing some entries."""

	def __init__(self, operation: RecycleOperation, cause: Exception) -> None:
		super().__init__(operation.name)
		self.operation = operation
		self.cause = cause


def _is_windows():
	return os.name == 'nt'


def _load_recycle_bin():
	project_root = Path(__file__).resolve().parents[2]
	import_roots = (
		project_root / 'src' / 'main' / 'python',
		project_root / 'src' / 'main' / 'resources' / 'base' / 'Plugins' / 'Core',
	)
	for import_root in import_roots:
		if str(import_root) not in sys.path:
			sys.path.insert(0, str(import_root))
	from core import recycle_bin
	return recycle_bin


def cleanup_session(session_root: Path | str,
		record_removed: Callable[[int], None] | None = None) -> int:
	"""Remove trash entries whose original paths belong to this session."""
	if not _is_windows():
		return 0

	recycle_bin = _load_recycle_bin()
	root = ntpath.normpath(str(session_root)).casefold()
	removed = 0
	removal_error = None
	enumeration_errors: tuple[type[Exception], ...] = (OSError,)
	if os.name == 'nt':
		from pywintypes import error as WindowsError
		enumeration_errors += (WindowsError,)
	try:
		for entry in recycle_bin.iter_entries(str(session_root), for_cleanup=True):
			if not _belongs_to_session(root, entry.original_path):
				continue
			try:
				recycle_bin.remove_entry(entry, missing_ok=True)
			except OSError as error:
				if removal_error is None:
					removal_error = error
				continue
			removed += 1
			if record_removed is not None:
				record_removed(removed)
	except enumeration_errors as error:
		raise RecycleCleanupError(RecycleOperation.ENUMERATE, error) from error
	if removal_error is not None:
		raise RecycleCleanupError(RecycleOperation.REMOVE_ENTRY, removal_error)
	return removed


def _belongs_to_session(root: str, original_path: str) -> bool:
	original_path = ntpath.normpath(original_path).casefold()
	try:
		return ntpath.commonpath((root, original_path)) == root
	except ValueError:
		return False
