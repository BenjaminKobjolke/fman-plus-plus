"""Exercise label updates after deleting or undoing real filesystem changes."""
from collections.abc import Callable
from datetime import datetime, timezone
from os import replace
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from core.color_label_results import Label, LabelSnapshot, MoveResult
from core.commands.deletion import MoveToTrash, delete, trash
from core.commands.undo import Undo
from core.folder_colors import load_colors, set_colors
from core.recycle_bin import RecycleBinEntry
from core.tests.commands.color_label_case import ColorLabelCommandTestCase
from core.undo_history import MoveRecord, RenameRecord, TrashRecord, history
from fman import PLATFORM, Task
from fman.url import as_url


class ColorLabelUndoDeletionTest(ColorLabelCommandTestCase):
	def setUp(self) -> None:
		super().setUp()
		self._use_progress_dialog()
		self.enterContext(patch('core.elevation.move', return_value=False))
		self.enterContext(patch('core.elevation.delete', return_value=False))
		self.enterContext(patch('core.commands.deletion.remove_comments'))
		self.enterContext(patch('core.commands.undo.move_comments'))
		self.enterContext(patch('core.commands.undo.restore_comments'))
		self.alert = self.enterContext(patch('core.commands.undo.show_alert'))

	def test_undo_rename_moves_a_directory_and_its_labelled_children(self) -> None:
		child = self.item('renamed/child.txt', 'red')
		root = child.parent
		set_colors([as_url(root)], 'blue')
		original = root.with_name('original')
		history.record(RenameRecord(((as_url(original), as_url(root)),)))

		Undo(self.pane)()

		self.assertTrue((original / child.name).is_file())
		self.assertFalse(root.exists())
		self._assert_labels({original: 'blue', original / child.name: 'red'})
		self.repaint.assert_any_call(self.pane)
		self.repaint.assert_any_call(self.other_pane)

	def test_undo_recorded_swap_restores_both_labels(self) -> None:
		first = self.item('first.txt', 'blue')
		second = self.item('second.txt', 'red')
		first.write_text('from second', encoding='utf-8')
		second.write_text('from first', encoding='utf-8')
		staging = first.with_suffix('.tmp')
		history.record(MoveRecord((
			(as_url(staging), as_url(second)),
			(as_url(second), as_url(first)),
			(as_url(first), as_url(staging)),
		)))

		Undo(self.pane)()

		self.alert.assert_not_called()
		self.assertEqual('from first', first.read_text(encoding='utf-8'))
		self.assertEqual('from second', second.read_text(encoding='utf-8'))
		self.assertFalse(staging.exists())
		self._assert_labels({first: 'red', second: 'blue'})

	def test_canceled_background_undo_moves_labels_of_completed_children(self) -> None:
		first = self.item('moved/first.txt', 'red')
		other = self.item('moved/other.txt', 'blue')
		original = self.folder / 'original'
		history.record(MoveRecord(((as_url(original), as_url(first.parent)),)))
		first_target = original / first.name

		def prepare(*_urls):
			return [
				Task('Creating parent', fn=original.mkdir),
				self._move_then_cancel(first, first_target),
				Task('Moving other', fn=lambda: other.rename(original / other.name)),
			]

		with patch('core.commands.undo.prepare_move', side_effect=prepare):
			Undo(self.pane)()

		self.assertTrue(first_target.is_file())
		self.assertTrue(other.is_file())
		self._assert_labels({first_target: 'red', other: 'blue'})
		self.pane.place_cursor_at.assert_not_called()

	def test_elevated_undo_uses_only_confirmed_destinations(self) -> None:
		moved = self.item('moved.txt', 'red')
		skipped = self.item('skipped.txt', 'blue')
		actual = self.folder / 'actual (2).txt'
		history.record(MoveRecord((
			(as_url(self.folder / 'original.txt'), as_url(moved)),
			(as_url(self.folder / 'not-restored.txt'), as_url(skipped)),
		)))

		def elevate(urls, _directory, _name, *, on_completed=None):
			if urls == [as_url(moved)]:
				moved.rename(actual)
				if on_completed is not None:
					on_completed((MoveResult(as_url(moved), as_url(actual)),))
			return True

		with (
			patch('core.elevation.move', side_effect=elevate),
			patch.object(self.config, 'save_json', wraps=self.config.save_json) as save,
		):
			Undo(self.pane)()

		save.assert_called_once()
		self.pane.place_cursor_at.assert_called_once_with(as_url(actual))
		self._assert_labels({actual: 'red', skipped: 'blue'})

	def test_canceling_permanent_delete_keeps_surviving_labels(self) -> None:
		first = self.item('delete/first.txt', 'red')
		other = self.item('delete/other.txt', 'blue')
		root = first.parent
		set_colors([as_url(root)], 'green')

		def unlink_one():
			first.unlink()
			self.dialog.canceled = True

		with (
			patch('core.commands.deletion._use_windows_batch', return_value=False),
			patch('core.commands.deletion.prepare_delete', return_value=[
				Task('Deleting first', fn=unlink_one),
				Task('Deleting other', fn=other.unlink),
			]),
		):
			delete([as_url(root)])

		self.assertFalse(first.exists())
		self.assertTrue(other.is_file())
		self._assert_labels({root: 'green', other: 'blue'})
		first.touch()
		self.assertNotIn(as_url(first), load_colors())
		self.assertIsNone(history.pop())

	def test_elevated_error_removes_only_labels_of_items_that_disappeared(self) -> None:
		first = self.item('first.txt', 'red')
		other = self.item('other.txt', 'blue')
		missing = self.item('already-missing.txt', 'green')
		missing.unlink()

		def elevate(_urls, *, to_trash):
			self.assertFalse(to_trash)
			first.unlink()
			raise PermissionError('Could not delete the other item')

		with (
			patch('core.elevation.delete', side_effect=elevate),
			self.assertRaisesRegex(PermissionError, 'Could not delete'),
		):
			delete([as_url(first), as_url(other), as_url(missing)])

		self._assert_labels({other: 'blue', missing: 'green'})

	@skipUnless(PLATFORM == 'Windows', 'Uses the Windows shell batch path')
	def test_undo_restores_tree_labels_after_windows_trash_cancellation(self) -> None:
		child = self.item('trashed/child.txt', 'red')
		missing_child = self.item('trashed/missing-after-trash.txt', 'purple')
		root = child.parent
		other = self.item('kept.txt', 'blue')
		set_colors([as_url(root)], 'green')
		recycled = self.folder / 'recycled'

		def recycle(_paths, _task, *, to_trash):
			self.assertTrue(to_trash)
			root.rename(recycled)
			raise Task.Canceled()

		with (
			patch('core.trash_win.delete', side_effect=recycle),
			patch('core.commands.deletion.confirm_trash', return_value=True),
		):
			MoveToTrash(self.pane)([as_url(root), as_url(other)])

		self._assert_labels({other: 'blue'})
		(recycled / missing_child.name).unlink()

		def restore(_entry, **kwargs):
			recycled.rename(root)
			if on_restored := kwargs.get('on_restored'):
				on_restored()

		with (
			patch('core.commands.undo.find_entry', return_value=object()) as find,
			patch('core.commands.undo.restore_entry', side_effect=restore),
		):
			Undo(self.pane)()

		find.assert_called_once_with(as_url(root))
		self.assertTrue(child.is_file())
		self._assert_labels({root: 'green', child: 'red', other: 'blue'})

	def test_partial_trash_restore_keeps_the_occupied_paths_label(self) -> None:
		first = self.item('first.txt', 'red')
		second = self.item('second.txt', 'blue')
		recycled = self.folder / 'recycled'
		recycled.mkdir()

		def elevate(_urls, *, to_trash):
			self.assertTrue(to_trash)
			for path in (first, second):
				path.rename(recycled / path.name)
			set_colors([as_url(first)], 'orange')
			return True

		with patch('core.elevation.delete', side_effect=elevate):
			trash([as_url(first), as_url(second)])
		self._assert_labels({})
		second = self.item(second.name, 'green')

		def restore(path, **kwargs):
			if path.exists():
				raise FileExistsError('occupied')
			(recycled / path.name).rename(path)
			if on_restored := kwargs.get('on_restored'):
				on_restored()

		with (
			patch('core.commands.undo.PLATFORM', 'Windows'),
			patch('core.commands.undo.find_entry', side_effect=[first, second]),
			patch('core.commands.undo.restore_entry', side_effect=restore),
		):
			Undo(self.pane)()

		self.assertTrue(first.is_file())
		self.assertTrue((recycled / second.name).is_file())
		self.assertIn('second.txt: occupied', self.alert.call_args.args[0])
		self._assert_labels({first: 'orange', second: 'green'})

	@skipUnless(PLATFORM == 'Windows', 'Uses Recycle Bin metadata cleanup')
	def test_restore_labels_when_recycle_metadata_cleanup_fails(self) -> None:
		source = self.item('source.txt', 'red')
		data = self.folder / 'recycled'

		def elevate(_urls, *, to_trash):
			source.rename(data)
			return True

		with patch('core.elevation.delete', side_effect=elevate):
			trash([as_url(source)])
		self._assert_labels({})
		entry = RecycleBinEntry(
			str(source), str(data), str(self.folder / 'metadata'),
			datetime.now(timezone.utc), 1
		)

		with (
			patch('core.commands.undo.find_entry', return_value=entry),
			patch('core.recycle_bin.remove', side_effect=PermissionError('metadata')),
		):
			Undo(self.pane)()

		self.assertTrue(source.is_file())
		self.assertIn('metadata', self.alert.call_args.args[0])
		self._assert_labels({source: 'red'})

	def test_save_failure_preserves_completed_delete_and_old_labels(self) -> None:
		source = self.item('delete.txt', 'red')
		with patch('core.commands.deletion._use_windows_batch', return_value=False):
			self._fail_save_during(lambda: delete([as_url(source)]))
		self.assertFalse(source.exists())
		self._assert_labels({source: 'red'})

	def test_save_failure_preserves_a_completed_reverse_move(self) -> None:
		moved = self.item('moved.txt', 'red')
		original = self.folder / 'original.txt'
		history.record(MoveRecord(((as_url(original), as_url(moved)),)))
		self._fail_save_during(Undo(self.pane))
		self.assertTrue(original.is_file())
		self.assertFalse(moved.exists())
		self._assert_labels({moved: 'red'})

	def test_save_failure_preserves_a_completed_trash_restore(self) -> None:
		data = self.item('recycled.txt')
		original = self.folder / 'original.txt'
		url = as_url(original)
		history.record(TrashRecord((url,), labels=LabelSnapshot((Label(url, 'red'),))))

		def restore(_entry, *, on_restored):
			data.rename(original)
			on_restored()

		with (
			patch('core.commands.undo.PLATFORM', 'Windows'),
			patch('core.commands.undo.find_entry', return_value=object()),
			patch('core.commands.undo.restore_entry', side_effect=restore),
		):
			self._fail_save_during(Undo(self.pane))
		self.assertTrue(original.is_file())
		self._assert_labels({})

	def _fail_save_during(self, run: Callable[[], None]) -> None:
		with (
			patch.object(self.config, 'save_json', side_effect=OSError('disk error')),
			patch('core.color_label_operations.show_alert') as alert,
		):
			run()
		alert.assert_called_once()
		self.assertIn('disk error', alert.call_args.args[0])
		self.repaint.assert_not_called()

	def _move_then_cancel(self, source: Path, destination: Path) -> Task:
		def move():
			replace(source, destination)
			self.dialog.canceled = True

		task = Task('Moving first', fn=move)
		task.moved_urls = (as_url(source), as_url(destination))
		return task
