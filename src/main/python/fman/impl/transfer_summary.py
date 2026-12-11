"""Shared timing and count formatting for completed file transfers."""

from enum import Enum
from threading import Lock
from time import monotonic
from typing import Callable


STATUS_TIMEOUT = 8


class TransferVerb(Enum):
	COPY = 'Copied'
	MOVE = 'Moved'
	EXTRACT = 'Extracted'


class TransferSummary:
	"""Track selected entries and report one successful transfer outcome."""

	def __init__(
		self, verb: TransferVerb, clock: Callable[[], float] = monotonic
	):
		self._verb = verb
		self._clock = clock
		self._started = clock()
		self._finished: float | None = None
		self._complete = True
		self._files: set[str] = set()
		self._folders: set[str] = set()
		self._lock = Lock()

	def add_selection(self, url: str, is_dir: bool) -> None:
		with self._lock:
			(self._folders if is_dir else self._files).add(url)

	def mark_incomplete(self) -> None:
		with self._lock:
			self._complete = False

	@property
	def is_complete(self) -> bool:
		with self._lock:
			return self._complete

	@property
	def elapsed_seconds(self) -> float:
		with self._lock:
			finished = self._finished
		return max(
			0.0,
			(finished if finished is not None else self._clock()) - self._started,
		)

	@property
	def selected_count(self) -> int:
		with self._lock:
			return len(self._files) + len(self._folders)

	@property
	def selection_text(self) -> str:
		with self._lock:
			files, folders = len(self._files), len(self._folders)
		if files and folders:
			return '%s and %s' % (
				self._count(files, 'selected file', 'selected files'),
				self._count(folders, 'selected folder', 'selected folders'),
			)
		if files:
			return self._count(files, 'selected file', 'selected files')
		if folders:
			return self._count(folders, 'selected folder', 'selected folders')
		return 'no selected files or folders'

	def freeze(self) -> float:
		with self._lock:
			if self._finished is None:
				self._finished = self._clock()
			return max(0.0, self._finished - self._started)

	def finish(self) -> str | None:
		with self._lock:
			if self._finished is None:
				self._finished = self._clock()
			if not self._complete or not (self._files or self._folders):
				return None
			files = len(self._files)
			folders = len(self._folders)
			elapsed = max(0.0, self._finished - self._started)
		return self._format(files, folders, elapsed)

	def _format(self, files: int, folders: int, elapsed: float) -> str:
		counts = []
		if files:
			counts.append(self._count(files, 'file', 'files'))
		if folders:
			counts.append(self._count(folders, 'folder', 'folders'))
		if not counts:
			return '%s no selected files or folders in %.1f s' % (
				self._verb.value, elapsed
			)
		if len(counts) == 1:
			selection = counts[0]
		else:
			selection = '%s and %s' % (counts[0], counts[1])
		return '%s %s in %.1f s' % (
			self._verb.value, selection, elapsed
		)

	@staticmethod
	def _count(count: int, singular: str, plural: str) -> str:
		return '{:,} {}'.format(count, singular if count == 1 else plural)
