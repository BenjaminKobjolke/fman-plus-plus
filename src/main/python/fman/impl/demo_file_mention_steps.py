"""Steps and expected results of the focused FileMention limit demos."""

from dataclasses import dataclass
from enum import Enum
from typing import Union


FILE_COUNT = 250_000
CAP = 200_000


class FileMentionExpectation(Enum):
	CAPPED = 'capped'
	DEFAULT = 'default'

	@property
	def count(self) -> int:
		return CAP if self is FileMentionExpectation.CAPPED else FILE_COUNT

	@property
	def truncated(self) -> bool:
		return self is FileMentionExpectation.CAPPED

	@property
	def prefix(self) -> str:
		return 'file-mention-limit' if self.truncated else 'file-mention-default'

	@property
	def demo_id(self) -> int:
		return 62 if self.truncated else 63


@dataclass(frozen=True)
class FileMentionSnapshot:
	title: str
	query: str
	progress_row_visible: bool
	progress_label_visible: bool
	busy_visible: bool
	progress_text: str


@dataclass(frozen=True)
class PrepareFileMentionDemo:
	demo_id: int


@dataclass(frozen=True)
class OpenFileMentionSearch:
	expectation: FileMentionExpectation


@dataclass(frozen=True)
class CaptureFileMentionResult:
	expectation: FileMentionExpectation


FileMentionStep = Union[
	PrepareFileMentionDemo, OpenFileMentionSearch, CaptureFileMentionResult,
]
FILE_MENTION_STEPS = (
	PrepareFileMentionDemo, OpenFileMentionSearch, CaptureFileMentionResult,
)


def is_settled_file_mention(
	snapshot: FileMentionSnapshot, expectation: FileMentionExpectation,
	*, title: str, query: str, expected_text: str,
) -> bool:
	return (
		snapshot.title == title
		and snapshot.query == query
		and snapshot.progress_row_visible
		and snapshot.progress_label_visible
		and not snapshot.busy_visible
		and bool(snapshot.progress_text)
		and snapshot.progress_text == expected_text
	)


def expected_progress_text(expectation: FileMentionExpectation) -> str:
	from core.commands.file_mention import progress_texts
	from core.quicksearch_progress import mention_progress

	return mention_progress(
		'count', expectation.count, True, expectation.truncated, progress_texts(),
	)[1]
