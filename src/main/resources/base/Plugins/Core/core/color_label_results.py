"The labels present before an operation and its settled, confirmed move results."
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum, auto
from functools import cache
from pathlib import Path, PurePosixPath

from core.folder_colors import load_colors
from fman import PLATFORM
from fman.url import as_os_path, dirname, splitscheme


_LOCAL_SCHEME = 'file://'


@dataclass(frozen=True)
class Label:
	url: str
	color: str


@dataclass(frozen=True)
class LabelSnapshot:
	labels: tuple[Label, ...]

	def within(self, roots: Iterable[str]) -> 'LabelSnapshot':
		root_keys = {LabelPath.from_url(url).key for url in roots}
		if not root_keys:
			return LabelSnapshot(())
		return LabelSnapshot(tuple(
			label for label in self.labels
			if _selected_prefix(LabelPath.from_url(label.url).key, root_keys)
		))


class MoveKind(Enum):
	"""How much a confirmed result says about its source and destination."""

	ITEM = auto()
	TREE = auto()
	MERGE = auto()  # The source directory was removed after merging its children.
	REPLACE_FILE = auto()
	CLEAR_DESTINATION = auto()  # The replacement was rolled back to its source.
	LOST_SOURCE = auto()  # A later move in this batch replaced the incoming file.


@dataclass(frozen=True)
class MoveResult:
	"""A settled result for one item or a whole subtree.

	Report merged children individually. Report the merge root only once its
	source directory has been removed.
	"""

	source: str
	destination: str
	kind: MoveKind = MoveKind.ITEM


@dataclass(frozen=True)
class LabelPath:
	"""A scheme and lexical path with the original component spelling."""

	scheme: str
	parts: tuple[str, ...]

	@classmethod
	def from_url(cls, url: str) -> 'LabelPath':
		scheme, path = splitscheme(url)
		return cls(scheme, PurePosixPath(path).parts)

	@property
	def key(self) -> tuple[str, ...]:
		parts = self.parts
		if self.scheme == _LOCAL_SCHEME and PLATFORM == 'Windows':
			parts = tuple(part.lower() for part in parts)
		return (self.scheme, *parts)


def snapshot_labels(roots: Iterable[str]) -> LabelSnapshot:
	"""Capture selected labels and their descendants by inspecting stored URLs."""
	root_keys = {LabelPath.from_url(url).key for url in roots}
	if not root_keys:
		return LabelSnapshot(())
	is_link = cache(is_directory_link)
	labels = (
		Label(url, color) for url, color in load_colors().items()
		if _is_selected(url, root_keys, is_link)
	)
	return LabelSnapshot(tuple(labels))


def _is_selected(url, root_keys, is_link):
	try:
		path = LabelPath.from_url(url)
	except ValueError:
		# Older profiles can contain URLs entered by hand.
		return False
	key = path.key
	prefix_length = _selected_prefix(key, root_keys)
	return bool(prefix_length) and (
		path.scheme != _LOCAL_SCHEME
		or not _crosses_link(url, len(key) - prefix_length, is_link)
	)


def _selected_prefix(
	key: tuple[str, ...], roots: set[tuple[str, ...]]
) -> int:
	return next(
		(length for length in range(len(key), 0, -1) if key[:length] in roots), 0
	)


def _crosses_link(url, parent_count, is_link):
	parents = []
	for _ in range(parent_count):
		url = dirname(url)
		parents.append(url)
	# Check from the root down so even the link probes stay inside the moved tree.
	return any(is_link(parent) for parent in reversed(parents))


def is_directory_link(url: str) -> bool:
	path = Path(as_os_path(url))
	return path.is_symlink() or path.is_junction()
