"""Exercise confirmed changes and Undo on a temporary local filesystem."""

import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

from core.change_planner import ChangePlan, PlanContext, ordered_moves, plan_changes
from core.change_runner import ApplyChangesResult, apply_changes
from core.commands.undo import Undo
from core.described_changes import ChangeOperation, ChangeOperationType
from core.descript_ion import get_comment, set_comment
from core.folder_colors import load_colors, set_colors
from core.tests.commands.color_label_case import ColorLabelCommandTestCase
from core.undo_history import CopyRecord, MoveRecord, TrashRecord, history
from fman import PLATFORM, Task
from fman.fs import prepare_copy, prepare_move
from fman.url import as_os_path, as_url, splitscheme


class ChangeRunnerTest(ColorLabelCommandTestCase):

	def setUp(self) -> None:
		super().setUp()
		self._use_progress_dialog()
		self.enterContext(patch('core.elevation.move', return_value=False))
		self.alert = self.enterContext(patch('core.commands.undo.show_alert'))

	def test_copy_before_move_and_move_before_trash(self) -> None:
		source = self.item('source.txt')
		source.write_text('original', encoding='utf-8')
		set_comment([as_url(source)], 'Source comment')
		obsolete = self.item('old.txt')
		copied = self.folder / 'backup.txt'
		moved = self.folder / 'new' / 'nested' / source.name
		plan = self._plan(
			ChangeOperation(ChangeOperationType.DELETE, obsolete.name, None, False),
			ChangeOperation(
				ChangeOperationType.MOVE, source.name, 'new/nested/source.txt', False,
			),
			ChangeOperation(ChangeOperationType.COPY, source.name, copied.name, False),
		)

		def recycle(urls: list[str], *, to_trash: bool) -> bool:
			self.assertEqual([as_url(obsolete)], list(urls))
			self.assertTrue(to_trash)
			self.assertEqual('original', copied.read_text(encoding='utf-8'))
			self.assertEqual('original', moved.read_text(encoding='utf-8'))
			self.assertEqual('Source comment', get_comment(as_url(copied)))
			self.assertEqual('Source comment', get_comment(as_url(moved)))
			self.assertFalse(source.exists())
			obsolete.rename(self.folder / 'recycled.txt')
			return True

		with patch('core.elevation.delete', side_effect=recycle):
			result = apply_changes(self.pane, plan)

		self.assertIsNone(result.error)
		self.assertFalse(result.canceled)
		self.assertEqual((), result.unrun_steps)
		self.assertEqual(TrashRecord((as_url(obsolete),)), history.pop())
		self.assertEqual(MoveRecord(((as_url(source), as_url(moved)),)), history.pop())
		self.assertEqual(CopyRecord(((as_url(source), as_url(copied)),)), history.pop())
		self.assertIsNone(history.pop())
		self.assertGreater(self.dialog.task_size, 0)
		self.assertEqual(self.dialog.task_size, self.dialog.get_progress())

	def test_swap_preserves_contents_colors_and_comments_and_undo_restores_them(
		self
	) -> None:
		first = self.item('a.txt', 'red')
		second = self.item('b.txt', 'blue')
		for path in (first, second):
			path.write_text(path.name, encoding='utf-8')
			set_comment([as_url(path)], path.name)
		plan = self._swapping(first, second)

		result = apply_changes(self.pane, plan)

		self.assertIsNone(result.error)
		self.assertEqual((), result.temporary_urls)
		self._assert_files(first, second.name, second, first.name)
		self._assert_labels({first: 'blue', second: 'red'})
		record = history.pop()
		self.assertEqual(MoveRecord(ordered_moves(plan, self._exists)[::-1]), record)
		self.assertIsNone(history.pop())
		history.record(record)

		Undo(self.pane)()

		self.alert.assert_not_called()
		self._assert_files(first, first.name, second, second.name)
		self._assert_labels({first: 'red', second: 'blue'})
		self.assertCountEqual([first, second], self.folder.glob('*.txt'))
		self.assertEqual([], list(self.folder.glob('*.fman-rename-tmp*')))

	def test_target_created_after_planning_stops_batch_without_overwrite(self) -> None:
		source = self.item('source.txt')
		obsolete = self.item('old.txt')
		target = self.folder / 'occupied.txt'
		plan = self._plan(
			ChangeOperation(ChangeOperationType.COPY, source.name, 'backup.txt', False),
			ChangeOperation(
				ChangeOperationType.RENAME, source.name, target.name, False,
			),
			ChangeOperation(ChangeOperationType.DELETE, obsolete.name, None, False),
		)
		target.write_text('new occupant', encoding='utf-8')

		with patch('core.change_runner.trash') as trash:
			result = apply_changes(self.pane, plan)

		self.assertIsInstance(result.error, FileExistsError)
		self.assertEqual(plan.steps[1], result.failed_step)
		self.assertEqual(plan.steps[2:], result.unrun_steps)
		self.assertFalse(result.canceled)
		self.assertEqual('new occupant', target.read_text(encoding='utf-8'))
		self.assertTrue(source.is_file())
		self.assertTrue(obsolete.is_file())
		trash.assert_not_called()
		self.assertEqual(CopyRecord(((
			as_url(source), as_url(self.folder / 'backup.txt'),
		),)), history.pop())
		self.assertIsNone(history.pop())

	def test_copy_preserves_an_existing_partial_file(self) -> None:
		source = self.item('source.txt')
		partial = self.item('backup.txt.fman-partial')
		plan = self._plan(
			ChangeOperation(ChangeOperationType.COPY, source.name, 'backup.txt', False),
		)

		result = apply_changes(self.pane, plan)

		self.assertIsInstance(result.error, FileExistsError)
		self.assertEqual(partial.name, partial.read_text(encoding='utf-8'))
		self.assertFalse((self.folder / 'backup.txt').exists())
		self.assertIsNone(history.pop())

	def test_move_does_not_create_folders_through_a_link_outside_the_pane(self) -> None:
		source = self.item('pane/source.txt')
		outside = self.folder / 'outside'
		outside.mkdir()
		self._symlink(source.parent / 'linked', outside, is_directory=True)
		operation = ChangeOperation(
			ChangeOperationType.MOVE, source.name, 'linked/new/file', False,
		)
		plan = plan_changes(
			(operation,), PlanContext(
				frozenset({source.name}), as_url(source.parent), None,
				PLATFORM == 'Windows', self._exists,
			),
		)

		result = apply_changes(self.pane, plan)

		self.assertIsInstance(result.error, OSError)
		self.assertEqual(plan.steps[0], result.failed_step)
		self.assertTrue(source.is_file())
		self.assertEqual([], list(outside.iterdir()))
		self.assertIsNone(history.pop())

	def test_broken_target_link_counts_as_occupied(self) -> None:
		source = self.item('source.txt')
		target = self.folder / 'link.txt'
		plan = self._plan(
			ChangeOperation(
				ChangeOperationType.RENAME, source.name, target.name, False,
			),
		)
		self._symlink(target, self.folder / 'missing.txt')

		result = apply_changes(self.pane, plan)

		self.assertIsInstance(result.error, FileExistsError)
		self.assertTrue(target.is_symlink())
		self.assertTrue(source.is_file())
		self.assertIsNone(history.pop())

	def test_partial_copy_is_recorded_without_copying_the_folder_comment(self) -> None:
		source = self.item('source/first.txt').parent
		self.item('source/second.txt')
		copied = self.folder / 'backup'
		set_comment([as_url(source)], 'Folder comment')
		plan = self._plan(
			ChangeOperation(ChangeOperationType.COPY, source.name, 'backup', False),
		)
		error = OSError('copy stalled')

		def interrupted_copy(source_url: str, target_url: str) -> Iterator[Task]:
			tasks = iter(prepare_copy(source_url, target_url))
			yield next(tasks)  # Create the destination directory.
			yield next(tasks)  # Copy only the first entry in the directory.
			raise error

		with patch('core.change_runner.prepare_copy', side_effect=interrupted_copy):
			result = apply_changes(self.pane, plan)

		self.assertIs(error, result.error)
		self.assertEqual(plan.steps[0], result.failed_step)
		self.assertEqual(1, len(list(copied.iterdir())))
		self.assertIsNone(get_comment(as_url(copied)))
		self.assertEqual(CopyRecord(((as_url(source), as_url(copied)),)), history.pop())
		self.assertIsNone(history.pop())

	def test_cancel_after_temporary_hop_reports_it_and_undo_restores_the_name(
		self
	) -> None:
		first = self.item('a.txt', 'red')
		second = self.item('b.txt', 'blue')
		obsolete = self.item('old.txt')
		plan = self._swapping(
			first, second,
			ChangeOperation(ChangeOperationType.DELETE, obsolete.name, None, False),
		)
		original, temporary = ordered_moves(plan, self._exists)[0]

		def cancel_after_first_move(path: str) -> None:
			if path == splitscheme(temporary)[1]:
				self.dialog.canceled = True

		with (
			patch.object(
				self.local, 'notify_file_added', side_effect=cancel_after_first_move,
			),
			patch('core.change_runner.trash') as trash,
		):
			result = apply_changes(self.pane, plan)

		self.assertTrue(result.canceled)
		self.assertIsNone(result.error)
		self.assertEqual(plan.steps, result.unrun_steps)
		self.assertEqual((temporary,), result.temporary_urls)
		self.assertIn('Undo', result.temporary_name_warning)
		trash.assert_not_called()
		record = history.pop()
		self.assertEqual(MoveRecord(((original, temporary),)), record)
		self.assertIsNone(history.pop())
		history.record(record)
		self._assert_labels({temporary: 'red', second: 'blue'})

		self.dialog.canceled = False
		Undo(self.pane)()

		self.alert.assert_not_called()
		self.assertTrue(first.is_file())
		self.assertFalse(self._exists(temporary))
		self._assert_labels({first: 'red', second: 'blue'})

	def test_cross_device_folder_move_keeps_the_folder_and_child_colors(self) -> None:
		child = self.item('source/child.txt', 'red')
		source = child.parent
		set_colors([as_url(source)], 'green')
		target = self.folder / 'moved'
		plan = self._plan(
			ChangeOperation(ChangeOperationType.MOVE, source.name, target.name, False),
		)

		with patch('core.change_runner.prepare_move', side_effect=self._streamed_move):
			result = apply_changes(self.pane, plan)

		self.assertIsNone(result.error)
		self._assert_labels({target: 'green', target / child.name: 'red'})

	def test_half_moved_folder_is_rolled_back_on_error_and_on_cancel(self) -> None:
		for canceled in (False, True):
			with self.subTest(canceled=canceled):
				self._assert_interrupted_folder_move(canceled)

	def _assert_interrupted_folder_move(self, canceled: bool) -> None:
		child = self.item(f'folder-{canceled}/child.txt', 'red')
		source = child.parent
		target = self.folder / 'moved'
		plan = self._plan(
			ChangeOperation(ChangeOperationType.MOVE, source.name, 'moved', False),
		)
		error = OSError('could not finish the move')

		def interrupted_move(source_url: str, target_url: str) -> Iterator[Task]:
			tasks = self._streamed_move(source_url, target_url)
			yield next(tasks)  # Create the destination directory.
			yield next(tasks)  # Move its first child, leaving the source directory.
			if canceled:
				self.dialog.canceled = True
				yield next(tasks)
			else:
				raise error

		with patch('core.change_runner.prepare_move', side_effect=interrupted_move):
			result = apply_changes(self.pane, plan)

		self.assertEqual(canceled, result.canceled)
		self.assertIs(None if canceled else error, result.error)
		self.assertTrue(child.is_file())
		self.assertFalse(target.exists())
		self.assertEqual('red', load_colors().get(as_url(child)))
		self.assertIsNone(history.pop())

	def test_move_that_cannot_be_rolled_back_keeps_its_comment(self) -> None:
		for canceled in (False, True):
			with self.subTest(canceled=canceled):
				self._assert_surviving_move_keeps_comment(canceled)

	def _assert_surviving_move_keeps_comment(self, canceled: bool) -> None:
		source = self.item(f'source-{canceled}.txt')
		target = self.folder / f'target-{canceled}.txt'
		set_comment([as_url(source)], 'Keep me')

		result, error = self._apply_surviving_move(source, target, canceled)

		self.assertEqual(canceled, result.canceled)
		self.assertIs(None if canceled else error, result.error)
		self.assertTrue(target.is_file())
		self.assertEqual('Keep me', get_comment(as_url(target)))
		self.assertIsNone(get_comment(as_url(source)))
		self.assertEqual(
			MoveRecord(((as_url(source), as_url(target)),)), history.pop(),
		)

	def test_comment_error_after_a_failed_rollback_keeps_the_move_error(self) -> None:
		source = self.item('source.txt')
		comment_error = OSError('comments are read only')

		with (
			patch('core.change_runner.move_comments', side_effect=comment_error),
			patch('core.change_runner.show_file_comment_error') as show_error,
		):
			result, error = self._apply_surviving_move(
				source, self.folder / 'target.txt', False,
			)

		self.assertIs(error, result.error)
		show_error.assert_called_once_with(comment_error)

	def _apply_surviving_move(
		self, source: Path, target: Path, canceled: bool,
	) -> tuple[ApplyChangesResult, OSError]:
		plan = self._plan(
			ChangeOperation(
				ChangeOperationType.RENAME, source.name, target.name, False,
			),
		)
		error = OSError('could not finish the move')

		def interrupted_move(source_url: str, target_url: str) -> Iterator[Task]:
			yield from prepare_move(source_url, target_url)
			raise Task.Canceled() if canceled else error

		with (
			patch('core.change_runner.prepare_move', side_effect=interrupted_move),
			patch('core.move_rollback._restore', side_effect=OSError('locked')),
		):
			return apply_changes(self.pane, plan), error

	def _streamed_move(self, source: str, target: str) -> Iterator[Task]:
		return self.local._prepare_move(source, target, use_rename=False)

	def _symlink(
		self, path: Path, target: Path, *, is_directory: bool = False,
	) -> None:
		try:
			path.symlink_to(target, target_is_directory=is_directory)
		except (NotImplementedError, OSError) as error:
			self.skipTest(f'Cannot create a test symlink: {error}')

	def _plan(self, *operations: ChangeOperation) -> ChangePlan:
		return plan_changes(operations, PlanContext(
			frozenset(op.source for op in operations), as_url(self.folder), None,
			PLATFORM == 'Windows', self._exists,
		))

	def _swapping(
		self, first: Path, second: Path, *operations: ChangeOperation,
	) -> ChangePlan:
		return self._plan(
			ChangeOperation(ChangeOperationType.RENAME, first.name, second.name, False),
			ChangeOperation(ChangeOperationType.RENAME, second.name, first.name, False),
			*operations,
		)

	def _assert_files(
		self, first: Path, first_text: str, second: Path, second_text: str,
	) -> None:
		for path, text in ((first, first_text), (second, second_text)):
			self.assertEqual(text, path.read_text(encoding='utf-8'))
			self.assertEqual(text, get_comment(as_url(path)))

	@staticmethod
	def _exists(url: str) -> bool:
		return os.path.lexists(as_os_path(url))
