"""Validate proposed file changes and order moves without accessing the filesystem."""
import ntpath
import re
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath
from unicodedata import category

from core.described_changes import ChangeOperation, ChangeOperationType
from fman.url import join, splitscheme


_MOVES = (ChangeOperationType.RENAME, ChangeOperationType.MOVE)
_TRANSFERS = (ChangeOperationType.COPY, ChangeOperationType.MOVE)
_TARGET_SEPARATOR = re.compile(r'[/\\]')
_TEMP_SUFFIX = '.fman-rename-tmp'


@dataclass(frozen=True)
class PlanContext:
	"""Names sent to the service, local pane locations and a target existence check."""

	sent_names: frozenset[str]
	folder_url: str
	other_folder_url: str | None
	windows_rules: bool
	exists: Callable[[str], bool]


@dataclass(frozen=True)
class PlannedChange:
	"""An accepted operation with resolved URLs."""

	operation: ChangeOperation
	source_url: str
	target_url: str | None


@dataclass(frozen=True)
class SkippedChange:
	"""A rejected operation and the reason to show in the preview."""

	operation: ChangeOperation
	reason: str


@dataclass(frozen=True)
class ChangePlan:
	"""Accepted and rejected proposals in their original order within each tuple."""

	steps: tuple[PlannedChange, ...]
	skipped: tuple[SkippedChange, ...]


def plan_changes(
	operations: Iterable[ChangeOperation], context: PlanContext
) -> ChangePlan:
	"""Check proposed operations before presenting them to the user."""
	candidates: dict[int, PlannedChange] = {}
	skipped: dict[int, SkippedChange] = {}
	changed_sources: set[tuple[str, ...]] = set()
	claimed_targets: set[tuple[str, ...]] = set()
	for index, op in enumerate(operations):
		step = _validate_operation(op, context)
		if step is None:
			continue
		if isinstance(step, SkippedChange):
			skipped[index] = step
			continue

		source = _location_key(step.source_url)
		target = _location_key(step.target_url) if step.target_url is not None else None
		changes_source = op.type is not ChangeOperationType.COPY
		if changes_source and source in changed_sources:
			skipped[index] = SkippedChange(op, 'Another change uses this source.')
			continue
		if target in claimed_targets:
			skipped[index] = SkippedChange(op, 'An earlier change has the same target.')
			continue
		candidates[index] = step
		if changes_source:
			changed_sources.add(source)
		if target is not None:
			claimed_targets.add(target)

	sent_paths = Counter(
		_location_key(join(context.folder_url, name)) for name in context.sent_names
	)
	while candidates:
		# A move that cannot run neither frees its name nor removes its subtree.
		rejected = (
			_occupied_targets(candidates, sent_paths, context)
			or _nested_targets(candidates)
		)
		if not rejected:
			break
		for index, reason in rejected.items():
			step = candidates.pop(index)
			skipped[index] = SkippedChange(step.operation, reason)

	return ChangePlan(
		tuple(candidates.values()), tuple(skipped[i] for i in sorted(skipped))
	)


def ordered_moves(
	plan: ChangePlan, exists: Callable[[str], bool]
) -> tuple[tuple[str, str], ...]:
	"""Return each move URL pair, with temporary hops before the final moves."""
	move_targets: set[tuple[str, ...]] = set()
	used = {_location_key(step.source_url) for step in plan.steps}
	moves = []
	for step in plan.steps:
		if step.target_url is not None:
			target = _location_key(step.target_url)
			# A transfer may create any of its destination's parents.
			used.update(target[:length] for length in range(1, len(target) + 1))
			if step.operation.type in _MOVES:
				move_targets.add(target)
				moves.append((step.source_url, step.target_url))

	# As in Power Rename, free every name a move needs before placing any files.
	hops = []
	final_moves = []
	for source, target in moves:
		if _location_key(source) in move_targets:
			temp = _temp_name(source, used, exists)
			used.add(_location_key(temp))
			hops.append((source, temp))
			source = temp
		final_moves.append((source, target))
	return tuple(hops + final_moves)


def _temp_name(
	source: str, used: set[tuple[str, ...]], exists: Callable[[str], bool]
) -> str:
	index = 0
	while True:
		candidate = source + _TEMP_SUFFIX + (str(index) if index else '')
		if _location_key(candidate) not in used and not exists(candidate):
			return candidate
		index += 1


def _validate_operation(
	op: ChangeOperation, context: PlanContext
) -> PlannedChange | SkippedChange | None:
	if op.source not in context.sent_names:
		return SkippedChange(op, 'The source was not included in the request.')
	folder_url = context.folder_url
	if op.other_pane:
		if op.type not in _TRANSFERS:
			return SkippedChange(op, 'Only copies and moves can use the other pane.')
		if not context.other_folder_url:
			return SkippedChange(op, 'The other pane has no local folder.')
		folder_url = context.other_folder_url

	source_url = join(context.folder_url, op.source)
	if op.type is ChangeOperationType.DELETE:
		return PlannedChange(op, source_url, None)

	target = op.target or ''
	parts = _TARGET_SEPARATOR.split(target)
	if (
		any(part in ('', '.', '..') for part in parts)
		or ':' in target
		or any(category(char) == 'Cc' for char in target)
	):
		return SkippedChange(op, 'The target must be a valid relative path.')
	if op.type is ChangeOperationType.RENAME and len(parts) != 1:
		return SkippedChange(op, 'A rename target must be a single name.')
	if context.windows_rules and any(ntpath.isreserved(part) for part in parts):
		return SkippedChange(op, 'The target contains a name that Windows reserves.')

	target_url = join(folder_url, *parts)
	if op.type in _MOVES and _location(target_url) == _location(source_url):
		return None
	if _is_inside(_location_key(target_url), _location_key(source_url)):
		return SkippedChange(op, 'The target is inside its own source.')
	return PlannedChange(op, source_url, target_url)


def _occupied_targets(
	steps: dict[int, PlannedChange], sent_paths: Counter[tuple[str, ...]],
	context: PlanContext
) -> dict[int, str]:
	moving = {
		_location_key(step.source_url): step.source_url for step in steps.values()
		if step.operation.type in _MOVES
	}
	rejected = {}
	for index, step in steps.items():
		target = step.target_url
		if target is None:
			continue
		key = _location_key(target)
		# Copies run before moves and cannot use a name that will be freed later.
		moving_source = moving.get(key) if step.operation.type in _MOVES else None
		if moving_source is None:
			occupied = key in sent_paths or context.exists(target)
		else:
			# On case-sensitive filesystems a second spelling may already exist.
			occupied = sent_paths[key] > 1 or (
				not context.windows_rules
				and _location(target) != _location(moving_source)
				and context.exists(target)
			)
		if occupied:
			rejected[index] = 'The target already exists.'
	return rejected


def _nested_targets(steps: dict[int, PlannedChange]) -> dict[int, str]:
	changed_sources = {
		_location_key(step.source_url) for step in steps.values()
		if step.operation.type is not ChangeOperationType.COPY
	}
	rejected = {}
	for index, step in steps.items():
		if step.target_url is not None:
			target = _location_key(step.target_url)
			if any(_is_inside(target, source) for source in changed_sources):
				rejected[index] = 'The target is inside a source that will change.'
	return rejected


def _location(url: str) -> tuple[str, ...]:
	scheme, path = splitscheme(url)
	return (scheme, *PurePosixPath(path).parts)


def _location_key(url: str) -> tuple[str, ...]:
	return tuple(part.casefold() for part in _location(url))


def _is_inside(path: tuple[str, ...], parent: tuple[str, ...]) -> bool:
	return len(path) > len(parent) and path[:len(parent)] == parent
