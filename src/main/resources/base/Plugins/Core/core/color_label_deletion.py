"""Verify deletions and restorations at selected paths and stored label URLs."""
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum, auto
from os import lstat

from core.color_label_results import LabelSnapshot, snapshot_labels
from fman.fs import exists
from fman.url import as_os_path, splitscheme


class _Presence(Enum):
	PRESENT = auto()
	MISSING = auto()
	UNKNOWN = auto()


@dataclass(frozen=True)
class DeletionResult:
	"""Confirmed local roots and the labels affected by the deletion."""

	local_urls: tuple[str, ...]
	removed_label_urls: frozenset[str]
	restorable_label_urls: frozenset[str]


@dataclass(frozen=True)
class DeletionSnapshot:
	"""Observe the selected roots and labelled entries without walking the disk."""

	roots: tuple[str, ...]
	labels: LabelSnapshot
	present: frozenset[str]

	@classmethod
	def capture(cls, urls: Iterable[str]) -> 'DeletionSnapshot':
		roots = tuple(dict.fromkeys(urls))
		labels = snapshot_labels(roots)
		labelled_schemes = {splitscheme(label.url)[0] for label in labels.labels}
		candidates = {
			url for url in roots
			if _is_local(url) or splitscheme(url)[0] in labelled_schemes
		}
		candidates.update(label.url for label in labels.labels)
		return cls(roots, labels, frozenset(
			url for url in candidates if _presence(url) is _Presence.PRESENT
		))

	def completed(self) -> DeletionResult:
		gone = {url for url in self.present if _presence(url) is _Presence.MISSING}
		removed_roots = tuple(url for url in self.roots if url in gone)
		local_urls = tuple(url for url in removed_roots if _is_local(url))
		removed = {label.url for label in self.labels.labels if label.url in gone}
		removed.update(label.url for label in self.labels.within(removed_roots).labels)
		return DeletionResult(
			local_urls,
			frozenset(removed),
			frozenset(
				label.url for label in self.labels.within(local_urls).labels
				if label.url in gone
			)
		)


def restored_labels(
	snapshot: LabelSnapshot, restored_urls: Iterable[str]
) -> LabelSnapshot:
	"""Keep the labels whose original entries are present after a restore."""
	return LabelSnapshot(tuple(
		label for label in snapshot.within(restored_urls).labels
		if _presence(label.url) is _Presence.PRESENT
	))


def _presence(url: str) -> _Presence:
	try:
		if _is_local(url):
			# lstat sees broken links and distinguishes a missing path from
			# access or device errors.
			lstat(as_os_path(url))
			return _Presence.PRESENT
		return _Presence.PRESENT if exists(url) else _Presence.MISSING
	except (FileNotFoundError, NotADirectoryError):
		return _Presence.MISSING
	except (OSError, ValueError, NotImplementedError):
		return _Presence.UNKNOWN


def _is_local(url: str) -> bool:
	return splitscheme(url)[0] == 'file://'
