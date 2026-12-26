"""Keep successful, undoable file operations for the current fman session."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from core.color_label_results import LabelSnapshot

if TYPE_CHECKING:
	from fman import DirectoryPane
	from fman.impl.pane_tabs import _ClosedTab


@dataclass(frozen=True)
class TrashRecord:
	urls: tuple
	comments: tuple = ()
	labels: LabelSnapshot = LabelSnapshot(())


@dataclass(frozen=True)
class RenameRecord:
	urls: tuple


@dataclass(frozen=True)
class CopyRecord:
	urls: tuple


@dataclass(frozen=True)
class MoveRecord:
	urls: tuple


@dataclass(frozen=True)
class TabCloseRecord:
	urls: tuple
	pane: 'DirectoryPane' = field(compare=False)
	closed: '_ClosedTab' = field(compare=False)


class UndoHistory:
	"""A small LIFO stack; records contain immutable URL snapshots."""

	def __init__(self):
		self._records = []

	def record(self, entry):
		if entry.urls:
			self._records.append(entry)

	def pop(self):
		if self._records:
			return self._records.pop()

	def clear(self):
		self._records[:] = []


history = UndoHistory()


def record_transfer(record_type, transfers, destinations_that_existed, exists):
	successful = tuple(
		(src_url, dst_url) for src_url, dst_url in transfers
		if dst_url in destinations_that_existed or exists(dst_url)
	)
	urls = tuple(
		pair for pair in successful if pair[1] not in destinations_that_existed
	)
	history.record(record_type(urls))
	return successful
