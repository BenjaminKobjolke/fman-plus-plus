"""Reconcile manual colours for the individual paths Robocopy moved."""

from __future__ import annotations

import ntpath
import os
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from fman.url import as_human_readable, as_url

from .jobs import Job
from .paths import canonical, contains, inspect_source, key

if TYPE_CHECKING:
	from core.color_label_results import (
		Label, LabelSnapshot, MoveKind, MoveResult
	)


@dataclass(frozen=True)
class _Candidate:
	source: str
	destination: str
	source_info: os.stat_result
	destination_info: os.stat_result | None


class MoveLabels:
	"""Collect confirmed changes from each started job and apply them once."""

	def __init__(self, move: bool) -> None:
		self._move = move
		self._labels: list[Label] = []
		self._moves: list[MoveResult] = []

	@contextmanager
	def track(self, job: Job, check: Callable[[], None]) -> Iterator[None]:
		if not self._move:
			yield
			return
		try:
			from core.color_label_results import snapshot_labels
		except ModuleNotFoundError as error:
			# The plugin can also run without the bundled Core on its import path.
			if error.name not in ('core', 'core.color_label_results'):
				raise
			yield
			return

		if job.filenames:
			sources = tuple(entry.path for entry in job.entries)
			destinations = tuple(ntpath.join(job.destination, name)
				for name in job.filenames)
		else:
			sources, destinations = (job.source,), (job.destination,)
		source_labels = snapshot_labels(map(as_url, sources))
		destination_labels = snapshot_labels(map(as_url, destinations))
		candidates = _capture_candidates(job, source_labels, destination_labels, check)
		try:
			yield
		finally:
			# The subprocess has exited, including after cancellation and timeout.
			self._labels.extend(source_labels.labels)
			self._moves.extend(_confirmed_moves(job, candidates))

	def apply(self) -> bool:
		if not self._moves:
			return False
		from core.color_label_operations import apply_moves
		from core.color_label_results import LabelSnapshot
		return apply_moves(LabelSnapshot(tuple(self._labels)), self._moves)


def _relative_paths(snapshot: LabelSnapshot, root: str) -> Iterator[str]:
	for label in snapshot.labels:
		path = as_human_readable(label.url)
		if contains(root, path):
			yield ntpath.relpath(path, root)


def _capture_candidates(
	job: Job, source_labels: LabelSnapshot, destination_labels: LabelSnapshot,
	check: Callable[[], None]
) -> list[_Candidate]:
	# Only stored labels can change. Probe both sides to include unlabelled
	# sources that might replace a labelled destination.
	relative_paths = {
		key(path): path for path in _relative_paths(destination_labels, job.destination)
	}
	relative_paths.update(
		(key(path), path) for path in _relative_paths(source_labels, job.source)
	)
	files = {key(name): name for name in job.filenames}
	candidates = []
	inspect = cache(_inspect)
	for path_key, relative in relative_paths.items():
		check()
		if files:
			filename = files.get(path_key)
			if filename is None:
				continue
			relative = filename
		source = ntpath.normpath(ntpath.join(job.source, relative))
		destination = ntpath.normpath(ntpath.join(job.destination, relative))
		try:
			source_info = _probe(job.source if not files else source, source, inspect)
			if source_info is None:
				continue
			destination_info = _probe(
				job.destination if not files else destination, destination, inspect,
			)
		except (OSError, ValueError):
			continue
		if (
			destination_info is None
			or stat.S_IFMT(source_info.st_mode) == stat.S_IFMT(destination_info.st_mode)
		):
			candidates.append(_Candidate(
				source, destination, source_info, destination_info
			))
	return candidates


def _inspect(path: str) -> os.stat_result | None:
	try:
		return inspect_source(path)
	except FileNotFoundError:
		return None


def _probe(
	root: str, path: str, inspect: Callable[[str], os.stat_result | None]
) -> os.stat_result | None:
	if key(root) != key(path):
		for part in ntpath.relpath(path, root).split(ntpath.sep):
			parent = inspect(root)
			if parent is None:
				return None
			if not stat.S_ISDIR(parent.st_mode):
				raise NotADirectoryError(root)
			root = ntpath.join(root, part)
	return inspect(path)


def _confirmed_moves(job: Job, candidates: list[_Candidate]) -> Iterator[MoveResult]:
	from core.color_label_results import MoveResult

	if not candidates:
		return
	inspect = cache(_inspect)
	for item in candidates:
		try:
			source_root = item.source if job.filenames else job.source
			if _probe(source_root, item.source, inspect) is not None:
				continue
			target_root = item.destination if job.filenames else job.destination
			target = _probe(target_root, item.destination, inspect)
			if target is None:
				continue
			actual_path = canonical(item.destination)
		except (OSError, ValueError):
			continue
		kind = _move_kind(item, target)
		if kind is None:
			continue
		# Keep the planned URL through a directory alias. A case difference in
		# the same path can be resolved without redirecting the label elsewhere.
		destination = (
			actual_path if key(actual_path) == key(item.destination)
			else item.destination
		)
		yield MoveResult(as_url(item.source), as_url(destination), kind)


def _move_kind(item: _Candidate, target: os.stat_result) -> MoveKind | None:
	"""Classify a move, or return None if the target is not the moved item."""
	from core.color_label_results import MoveKind

	previous = item.destination_info
	if stat.S_ISDIR(item.source_info.st_mode):
		if not stat.S_ISDIR(target.st_mode):
			return None
		return MoveKind.ITEM if previous is None else MoveKind.MERGE
	if (
		not stat.S_ISREG(target.st_mode)
		or target.st_size != item.source_info.st_size
	):
		return None
	if previous is None:
		return MoveKind.ITEM
	if _file_version(previous) == _file_version(target):
		return None
	return MoveKind.REPLACE_FILE


def _file_version(info: os.stat_result) -> tuple[int, int, int, int]:
	# Robocopy can update a file in place, keeping its filesystem identity.
	return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
