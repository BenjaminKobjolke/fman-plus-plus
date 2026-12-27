"""Coordinate driver processes without placing a lock inside a session folder."""

from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from math import ceil
import os
from pathlib import Path
from time import monotonic, sleep


LOCK_WAIT_SECONDS = 1.0
_POLL_SECONDS = 0.05


class SessionCleanupBusy(RuntimeError):
	"""The cleanup target is owned by another driver operation."""

	def __init__(self) -> None:
		super().__init__('fman UI session cleanup is busy. Retry shortly.')


@contextmanager
def lock_cleanup_path(path: Path, wait: float = LOCK_WAIT_SECONDS) -> Iterator[Path]:
	"""Lock the same path before, during and after its removal."""
	canonical = path.parent.resolve() / path.name
	key = sha256(os.fsencode(os.path.normcase(canonical))).hexdigest()
	acquire = _windows_mutex if os.name == 'nt' else _posix_lock
	with acquire(key, wait):
		yield canonical


@contextmanager
def _windows_mutex(key: str, wait: float) -> Iterator[None]:
	import win32event
	handle = win32event.CreateMutex(None, False, 'Global\\fman-ui-cleanup-' + key)
	try:
		result = win32event.WaitForSingleObject(handle, ceil(wait * 1000))
		if result == win32event.WAIT_TIMEOUT:
			raise SessionCleanupBusy()
		if result not in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
			raise RuntimeError('Could not acquire the fman UI cleanup mutex.')
		try:
			yield
		finally:
			win32event.ReleaseMutex(handle)
	finally:
		handle.Close()


@contextmanager
def _posix_lock(key: str, wait: float) -> Iterator[None]:
	# Keep the inode stable for waiters and independent of a caller's TEMP.
	locks = Path.home() / '.fman-ui-locks'
	locks.mkdir(mode=0o700, exist_ok=True)
	fd = os.open(locks / key, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
	try:
		_acquire_flock(fd, wait)
		yield
	finally:
		os.close(fd)


def _acquire_flock(fd: int, wait: float) -> None:
	import fcntl

	deadline = monotonic() + wait
	while True:
		try:
			fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
			return
		except BlockingIOError:
			remaining = deadline - monotonic()
			if remaining <= 0:
				raise SessionCleanupBusy() from None
			sleep(min(_POLL_SECONDS, remaining))
