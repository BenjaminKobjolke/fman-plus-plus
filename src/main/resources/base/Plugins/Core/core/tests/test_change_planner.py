from unittest import TestCase

from core.change_planner import PlanContext, ordered_moves, plan_changes
from core.described_changes import ChangeOperation, ChangeOperationType as Kind
from fman.url import join


_FOLDER = 'file:///work'
_OTHER = 'file:///backup'


def _rename(source: str, target: str) -> ChangeOperation:
	return ChangeOperation(Kind.RENAME, source, target, False)


def _context(
	names: tuple[str, ...], *, other: str | None = None, windows: bool = False,
	taken: tuple[str, ...] = ()
) -> PlanContext:
	existing = {join(_FOLDER, name) for name in names} | set(taken)
	if windows:
		existing = {url.casefold() for url in existing}

	def exists(url: str) -> bool:
		return (url.casefold() if windows else url) in existing

	return PlanContext(frozenset(names), _FOLDER, other, windows, exists)


class ChangePlannerTest(TestCase):
	def test_keeps_accepted_and_skipped_operations_in_answer_order(self):
		prefix = _rename('a', 'new-a')
		unsent = _rename('A', 'new-A')
		taken = _rename('b', 'existing')
		copy = ChangeOperation(Kind.COPY, 'a', r'docs\a', True)
		delete = ChangeOperation(Kind.DELETE, 'c', None, False)
		context = _context(
			('a', 'b', 'c'), other=_OTHER, taken=(join(_FOLDER, 'existing'),)
		)

		plan = plan_changes((prefix, unsent, taken, copy, delete), context)

		self.assertEqual(
			[(prefix, join(_FOLDER, 'a'), join(_FOLDER, 'new-a')),
			 (copy, join(_FOLDER, 'a'), join(_OTHER, 'docs/a')),
			 (delete, join(_FOLDER, 'c'), None)],
			[(step.operation, step.source_url, step.target_url) for step in plan.steps]
		)
		self.assertEqual([unsent, taken], [skip.operation for skip in plan.skipped])
		self.assertIn('source', plan.skipped[0].reason.lower())
		self.assertIn('exists', plan.skipped[1].reason.lower())

	def test_allows_many_copies_and_one_destructive_change_per_source(self):
		first = ChangeOperation(Kind.COPY, 'a', 'copy-a', False)
		second = ChangeOperation(Kind.COPY, 'a', 'docs/a', False)
		rename = _rename('a', 'new-a')
		duplicate_rename = _rename('a', 'another-a')
		delete = ChangeOperation(Kind.DELETE, 'a', None, False)
		move = ChangeOperation(Kind.MOVE, 'a', 'docs/new-a', False)

		plan = plan_changes(
			(first, rename, duplicate_rename, second, delete, move), _context(('a',))
		)

		self.assertEqual(
			[first, rename, second], [step.operation for step in plan.steps]
		)
		self.assertEqual(
			[duplicate_rename, delete, move], [skip.operation for skip in plan.skipped]
		)
		self.assertTrue(all('source' in skip.reason.lower() for skip in plan.skipped))

	def test_rejects_unsafe_relative_paths(self):
		for target in (
			'', '.', '..', 'a/../b', r'a\.\b', '/a', r'\a', 'C:/a', 'a/stream:name',
			'a//b', 'a/', 'a/\x00b', 'a/\nb', 'a/\x7fb', 'a/\x85b'
		):
			with self.subTest(target=target):
				op = ChangeOperation(Kind.MOVE, 'item', target, False)
				plan = plan_changes((op,), _context(('item',)))
				self.assertEqual((), plan.steps)
				self.assertEqual(op, plan.skipped[0].operation)
				self.assertIn('target', plan.skipped[0].reason.lower())

	def test_rename_requires_a_single_file_name(self):
		for target in ('docs/new', r'docs\new'):
			with self.subTest(target=target):
				plan = plan_changes((_rename('a', target),), _context(('a',)))
				self.assertEqual((), plan.steps)
				self.assertIn('rename', plan.skipped[0].reason.lower())

	def test_windows_restrictions_apply_to_each_component(self):
		devices = ('CON', 'PRN', 'AUX', 'NUL', 'COM1', 'COM9', 'LPT1', 'LPT9')
		targets = (
			'a<', 'a>', 'a"', 'a|', 'a?', 'a*', 'a.', 'a ',
			*devices, *(name.lower() + '.txt' for name in devices)
		)
		for target in targets:
			with self.subTest(target=target):
				op = ChangeOperation(Kind.MOVE, 'item', f'{target}/item', False)
				plan = plan_changes((op,), _context(('item',), windows=True))
				self.assertEqual((), plan.steps)
				self.assertIn('windows', plan.skipped[0].reason.lower())
				self.assertEqual(
					[op], [step.operation for step in plan_changes(
						(op,), _context(('item',))
					).steps]
				)

	def test_other_pane_requires_a_folder_and_a_transfer(self):
		for kind, target, other in (
			(Kind.RENAME, 'new', _OTHER), (Kind.DELETE, None, _OTHER),
			(Kind.MOVE, 'new', None), (Kind.COPY, 'new', None)
		):
			with self.subTest(kind=kind):
				op = ChangeOperation(kind, 'a', target, True)
				plan = plan_changes((op,), _context(('a',), other=other))
				self.assertEqual((), plan.steps)
				self.assertIn('pane', plan.skipped[0].reason.lower())

	def test_rejects_copy_onto_a_name_that_a_move_frees(self):
		copy = ChangeOperation(Kind.COPY, 'a', 'b', False)
		rename = _rename('b', 'c')
		plan = plan_changes((copy, rename), _context(('a', 'b')))
		self.assertEqual([rename], [step.operation for step in plan.steps])
		self.assertEqual(copy, plan.skipped[0].operation)
		self.assertIn('exists', plan.skipped[0].reason.lower())

	def test_rejects_target_freed_only_by_delete(self):
		move = ChangeOperation(Kind.MOVE, 'a', 'b', False)
		delete = ChangeOperation(Kind.DELETE, 'b', None, False)
		plan = plan_changes((move, delete), _context(('a', 'b')))
		self.assertEqual([delete], [step.operation for step in plan.steps])
		self.assertEqual(move, plan.skipped[0].operation)

	def test_skips_later_target_claim_in_same_folder_across_panes(self):
		for target in ('new', 'NEW'):
			with self.subTest(target=target):
				first = _rename('a', 'new')
				second = ChangeOperation(Kind.MOVE, 'b', target, True)
				context = _context(('a', 'b'), other='file:///WORK/')
				plan = plan_changes((first, second), context)
				self.assertEqual([first], [step.operation for step in plan.steps])
				self.assertEqual(second, plan.skipped[0].operation)
				self.assertIn('same target', plan.skipped[0].reason.lower())

	def test_checks_target_conflicts_when_one_pane_is_nested(self):
		first = ChangeOperation(Kind.MOVE, 'a', 'docs/new', False)
		second = ChangeOperation(Kind.COPY, 'b', 'new', True)
		plan = plan_changes(
			(first, second), _context(('a', 'b'), other=join(_FOLDER, 'docs'))
		)
		self.assertEqual([first], [step.operation for step in plan.steps])
		self.assertEqual(second, plan.skipped[0].operation)

	def test_rejects_moving_or_copying_a_folder_into_itself(self):
		for kind in (Kind.MOVE, Kind.COPY):
			with self.subTest(kind=kind):
				op = ChangeOperation(kind, 'docs', 'docs', True)
				context = _context(('docs',), other=join(_FOLDER, 'DOCS'))
				plan = plan_changes((op,), context)
				self.assertEqual((), plan.steps)
				self.assertIn('own source', plan.skipped[0].reason.lower())

	def test_rejects_target_inside_a_folder_that_will_change(self):
		copy = ChangeOperation(Kind.COPY, 'item', 'DOCS/new', False)
		sibling = ChangeOperation(Kind.MOVE, 'item', 'docs-old/new', False)
		for change in (
			ChangeOperation(Kind.DELETE, 'docs', None, False),
			ChangeOperation(Kind.MOVE, 'docs', 'archive/docs', False),
			_rename('docs', 'old')
		):
			with self.subTest(kind=change.type):
				plan = plan_changes((copy, sibling, change), _context(('item', 'docs')))
				self.assertEqual(
					[sibling, change], [step.operation for step in plan.steps]
				)
				self.assertEqual(copy, plan.skipped[0].operation)
				self.assertIn('inside', plan.skipped[0].reason.lower())

	def test_skipped_folder_rename_does_not_block_a_target_below_it(self):
		copy = ChangeOperation(Kind.COPY, 'item', 'docs/new', False)
		rename = _rename('docs', 'taken')
		plan = plan_changes(
			(copy, rename), _context(('item', 'docs'), taken=(join(_FOLDER, 'taken'),))
		)
		self.assertEqual([copy], [step.operation for step in plan.steps])
		self.assertEqual(rename, plan.skipped[0].operation)

	def test_prunes_blocked_moves_until_the_plan_stops_changing(self):
		ops = (_rename('a', 'b'), _rename('b', 'c'), _rename('c', 'taken'))
		context = _context(('a', 'b', 'c'), taken=(join(_FOLDER, 'taken'),))
		plan = plan_changes(ops, context)
		self.assertEqual((), plan.steps)
		self.assertEqual(list(ops), [skip.operation for skip in plan.skipped])

	def test_folder_conflict_can_block_a_move_onto_its_source(self):
		first = _rename('a', 'b')
		second = ChangeOperation(Kind.MOVE, 'b', 'docs/b', False)
		delete = ChangeOperation(Kind.DELETE, 'docs', None, False)
		plan = plan_changes((first, second, delete), _context(('a', 'b', 'docs')))
		self.assertEqual([delete], [step.operation for step in plan.steps])
		self.assertEqual([first, second], [skip.operation for skip in plan.skipped])

	def test_unchanged_operations_are_silent_and_do_not_claim_the_source(self):
		same_pane = ChangeOperation(Kind.MOVE, 'a', 'a', True)
		rename = _rename('a', 'new')
		context = _context(('a',), other=_FOLDER + '/')
		unchanged = plan_changes((_rename('a', 'a'), same_pane), context)
		self.assertEqual((), unchanged.steps)
		self.assertEqual((), unchanged.skipped)
		plan = plan_changes((same_pane, rename), context)
		self.assertEqual([rename], [step.operation for step in plan.steps])

	def test_target_kept_by_an_unchanged_source(self):
		change = _rename('a', 'b')
		plan = plan_changes((change, _rename('b', 'b')), _context(('a', 'b')))
		self.assertEqual((), plan.steps)
		self.assertEqual([change], [skip.operation for skip in plan.skipped])

	def test_existing_case_variant_is_not_a_free_target(self):
		for names, taken in ((('a', 'A'), ()), (('a',), (join(_FOLDER, 'A'),))):
			with self.subTest(names=names):
				plan = plan_changes((_rename('a', 'A'),), _context(names, taken=taken))
				self.assertEqual((), plan.steps)
				self.assertIn('exists', plan.skipped[0].reason.lower())


class OrderedMovesTest(TestCase):
	def assertMoveRoundTrip(
		self, names: tuple[str, ...], targets: tuple[str, ...],
		expected: tuple[tuple[str, str], ...], *, taken: tuple[str, ...] = ()
	) -> None:
		urls = tuple(join(_FOLDER, name) for name in taken)
		context = _context(names, windows=True, taken=urls)
		plan = plan_changes(tuple(map(_rename, names, targets)), context)
		self.assertEqual((), plan.skipped)
		moves = ordered_moves(plan, context.exists)
		self.assertEqual(
			tuple((join(_FOLDER, src), join(_FOLDER, dst)) for src, dst in expected),
			moves
		)
		start = {join(_FOLDER, name).casefold(): name for name in (*names, *taken)}
		saved = start.copy()
		self._replay(saved, moves)
		self.assertEqual(
			{join(_FOLDER, target).casefold(): source
			 for source, target in zip((*names, *taken), (*targets, *taken))},
			saved
		)
		self._replay(saved, tuple((dst, src) for src, dst in reversed(moves)))
		self.assertEqual(start, saved)

	def _replay(
		self, saved: dict[str, str], moves: tuple[tuple[str, str], ...]
	) -> None:
		for src, dst in moves:
			self.assertIn(src.casefold(), saved)
			self.assertNotIn(dst.casefold(), saved)
			saved[dst.casefold()] = saved.pop(src.casefold())

	def test_shift(self):
		self.assertMoveRoundTrip(
			('1.txt', '2.txt', '3.txt'), ('2.txt', '3.txt', '4.txt'),
			(('2.txt', '2.txt.fman-rename-tmp'), ('3.txt', '3.txt.fman-rename-tmp'),
			 ('1.txt', '2.txt'), ('2.txt.fman-rename-tmp', '3.txt'),
			 ('3.txt.fman-rename-tmp', '4.txt'))
		)

	def test_swap(self):
		self.assertMoveRoundTrip(
			('a', 'b'), ('b', 'a'),
			(('a', 'a.fman-rename-tmp'), ('b', 'b.fman-rename-tmp'),
			 ('a.fman-rename-tmp', 'b'), ('b.fman-rename-tmp', 'a'))
		)

	def test_case_only_rename_uses_a_temporary_name(self):
		self.assertMoveRoundTrip(
			('foo.txt',), ('Foo.txt',),
			(('foo.txt', 'foo.txt.fman-rename-tmp'),
			 ('foo.txt.fman-rename-tmp', 'Foo.txt'))
		)

	def test_temporary_name_avoids_existing_and_planned_targets(self):
		self.assertMoveRoundTrip(
			('a', 'b'), ('A', 'a.fman-rename-tmp1'),
			(('a', 'a.fman-rename-tmp2'), ('a.fman-rename-tmp2', 'A'),
			 ('b', 'a.fman-rename-tmp1')), taken=('a.fman-rename-tmp',)
		)

	def test_temporary_name_avoids_copy_target_and_its_parent(self):
		copy = ChangeOperation(Kind.COPY, 'a', 'a.fman-rename-tmp1/copy', False)
		other_copy = ChangeOperation(Kind.COPY, 'a', 'a.fman-rename-tmp', False)
		context = _context(('a',), windows=True)
		plan = plan_changes((copy, other_copy, _rename('a', 'A')), context)
		self.assertEqual((), plan.skipped)
		temp = join(_FOLDER, 'a.fman-rename-tmp2')
		self.assertEqual(
			((join(_FOLDER, 'a'), temp), (temp, join(_FOLDER, 'A'))),
			ordered_moves(plan, context.exists)
		)
