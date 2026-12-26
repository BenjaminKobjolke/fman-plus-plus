"Apply confirmed filesystem results to the saved manual colours."
from collections.abc import Callable, Container, Iterable, Sequence
from dataclasses import dataclass

from core.color_label_results import (
	Label, LabelPath, LabelSnapshot, MoveKind, MoveResult
)
from core.folder_colors import update_colors
from fman import show_alert
from fman.url import join


_SAVE_FAILED = 'Could not save the updated colour labels.\n\n%s'
_CHAIN_MOVE_KINDS = (MoveKind.ITEM, MoveKind.TREE)


@dataclass(frozen=True)
class RemovedLabels:
	"""The labels observed during removal and whether the mapping was saved."""

	snapshot: LabelSnapshot
	saved: bool


def apply_moves(snapshot: LabelSnapshot, results: Iterable[MoveResult]) -> bool:
	"""Persist settled moves in completion order and report whether colours changed."""
	moves = _join_move_chains(results)
	if not moves:
		return False
	return _save_update(lambda colors: _remap(colors, snapshot, moves))


def remove_labels(urls: frozenset[str]) -> RemovedLabels:
	"""Remove the latest labels for confirmed deletions in one save."""
	if not urls:
		return RemovedLabels(LabelSnapshot(()), False)
	removed: list[Label] = []

	def remove(colors: dict[str, str]) -> dict[str, str]:
		updated = {}
		for url, color in colors.items():
			if url in urls:
				removed.append(Label(url, color))
			else:
				updated[url] = color
		return updated

	saved = _save_update(remove)
	return RemovedLabels(LabelSnapshot(tuple(removed)), saved)


def restore_labels(snapshot: LabelSnapshot) -> bool:
	"""Restore labels at their confirmed original URLs in one save."""
	if not snapshot.labels:
		return False
	arrivals = {LabelPath.from_url(label.url).key: label for label in snapshot.labels}

	def restore(colors: dict[str, str]) -> dict[str, str]:
		updated = {
			url: color for url, color in colors.items()
			if not _matches_arrival(url, arrivals)
		}
		updated.update((label.url, label.color) for label in arrivals.values())
		return updated

	return _save_update(restore)


def _save_update(
	transform: Callable[[dict[str, str]], dict[str, str]]
) -> bool:
	try:
		return update_colors(transform)
	except (OSError, ValueError) as error:
		show_alert(_SAVE_FAILED % error)
		return False


def _join_move_chains(results: Iterable[MoveResult]) -> tuple[MoveResult, ...]:
	moves: dict[int, MoveResult] = {}
	by_destination: dict[tuple[str, ...], int] = {}
	for index, move in enumerate(results):
		previous = None
		if move.kind is not MoveKind.CLEAR_DESTINATION:
			source = LabelPath.from_url(move.source).key
			previous = by_destination.pop(source, None)
		if move.kind in _CHAIN_MOVE_KINDS and previous is not None:
			if moves[previous].kind in _CHAIN_MOVE_KINDS:
				move = MoveResult(
					moves.pop(previous).source, move.destination, move.kind
				)
		# Track the latest result at the destination, including replacements that
		# prevent a later move from continuing an earlier chain.
		by_destination[LabelPath.from_url(move.destination).key] = index
		moves[index] = move
	return tuple(moves.values())


def _remap(
	colors: dict[str, str], snapshot: LabelSnapshot, moves: Sequence[MoveResult]
) -> dict[str, str]:
	by_source = {
		LabelPath.from_url(move.source).key: i for i, move in enumerate(moves)
		if move.kind is not MoveKind.CLEAR_DESTINATION
	}
	incoming: list[list[Label]] = [[] for _ in moves]
	departed = set()
	for label in snapshot.labels:
		# Use the live colour of a captured URL, in case it was edited mid-transfer.
		color = colors.get(label.url)
		if color is None:
			continue
		path = LabelPath.from_url(label.url)
		match = _find_move(path.key, moves, by_source)
		if match is None:
			continue
		index, prefix_length = match
		move = moves[index]
		departed.add(label.url)
		if move.kind not in (MoveKind.MERGE, MoveKind.LOST_SOURCE):
			dest = join(move.destination, *path.parts[prefix_length - 1:])
			incoming[index].append(Label(dest, color))

	arrivals: dict[tuple[str, ...], Label | None] = {}
	for index, move in enumerate(moves):
		if move.kind in (MoveKind.REPLACE_FILE, MoveKind.CLEAR_DESTINATION):
			arrivals[LabelPath.from_url(move.destination).key] = None
		for label in incoming[index]:
			arrivals[LabelPath.from_url(label.url).key] = label
	if not departed and not arrivals:
		return colors

	# Stage departures before arrivals. A destination can also be another source.
	updated = {
		url: color for url, color in colors.items()
		if url not in departed and not _matches_arrival(url, arrivals)
	}
	updated.update((label.url, label.color) for label in arrivals.values() if label)
	return updated


def _find_move(
	key: tuple[str, ...], moves: Sequence[MoveResult],
	by_source: dict[tuple[str, ...], int]
) -> tuple[int, int] | None:
	for length in range(len(key), 0, -1):
		index = by_source.get(key[:length])
		if index is not None and (
			length == len(key) or moves[index].kind is MoveKind.TREE
		):
			return index, length
	return None


def _matches_arrival(url: str, arrivals: Container[tuple[str, ...]]) -> bool:
	try:
		return LabelPath.from_url(url).key in arrivals
	except ValueError:
		return False
