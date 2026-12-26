"""Exercise Core moves and renames with a real filesystem and profile."""
from os import replace
from pathlib import Path
from threading import Barrier
from unittest import skipUnless
from unittest.mock import Mock, patch
from zipfile import ZipFile

from core.commands.rename import rename_to
from core.commands.drop import DragAndDropListener
from core.commands.transfer import Move
from core.folder_colors import set_colors
from core.fs.local import LocalFileSystem
from core.fs.zip import ZipFileSystem
from core.tests.commands.color_label_case import ColorLabelCommandTestCase
from core.undo_history import history
from core.viewer_file_ops import rename_current
from fman import NO, PLATFORM, Task, YES
from fman.impl.overwrite_dialog import OverwriteChoice
from fman.url import as_os_path, as_url, join


class _MirrorFileSystem(LocalFileSystem):
	scheme = 'mirror://'

	def _url_to_os_path(self, path: str) -> str:
		return as_os_path('file://' + path)


class OrdinaryColorLabelFileOpsTest(ColorLabelCommandTestCase):
	def setUp(self) -> None:
		super().setUp()
		self._use_progress_dialog()
		self.enterContext(patch('core.commands.transfer.move_comments'))
		self.enterContext(patch('core.commands.rename.move_comments'))
		self.enterContext(patch('core.elevation.rename', return_value=False))
		self.enterContext(patch('core.elevation.move', return_value=False))
		self.enterContext(patch(
			'core.commands.transfer.run_queued',
			side_effect=lambda title, run: run()
		))
		self.enterContext(patch('core.commands.transfer.is_confirm_enabled',
								return_value=False))
		self.enterContext(patch('fman.show_status_message'))
		self.destination = self.folder / 'destination'
		self.destination.mkdir()

	def test_rename_carries_folder_and_descendant_labels(self) -> None:
		child = self.item('source/é.txt', 'red')
		root = child.parent
		set_colors([as_url(root)], 'blue')
		renamed = self.folder / 'renamed'
		with self._watch_save() as save:
			rename_to(self.pane, as_url(root), renamed.name)
		self.assertTrue((renamed / child.name).is_file())
		save.assert_called_once()
		self._assert_labels({renamed: 'blue', renamed / child.name: 'red'})
		self.repaint.assert_any_call(self.pane)
		self.repaint.assert_any_call(self.other_pane)
		self.assertEqual(2, self.repaint.call_count)

	def test_viewer_rename_uses_the_same_label_update(self) -> None:
		source = self.item('photo.jpg', 'purple')
		target = source.with_name('renamed.jpg')
		on_renamed = Mock()
		with (
			patch('core.viewer_file_ops.show_input', return_value=target.name),
			patch('core.viewer_file_ops._in_background', side_effect=lambda run: run()),
			patch('core.viewer_file_ops.viewer_status'),
		):
			rename_current(self.pane, as_url(source), on_renamed)
		on_renamed.assert_called_once_with(as_url(target))
		self.assertTrue(target.is_file())
		self._assert_labels({target: 'purple'})

	@skipUnless(PLATFORM == 'Windows', 'Exercises Windows path casing')
	def test_case_only_rename_keeps_the_new_spelling(self) -> None:
		source = self.item('Camel.txt', 'orange')
		target = source.with_name('camel.txt')
		rename_to(self.pane, as_url(source), target.name)
		self.assertIn(target.name, {path.name for path in self.folder.iterdir()})
		self._assert_labels({target: 'orange'})

	def test_drag_move_preserves_labels_from_two_workers_in_one_save(self) -> None:
		first = self.item('source/a.txt', 'red')
		second = self.item('source/b.txt', 'blue')
		self.pane.run_command.side_effect = (
			lambda command, args: Move(self.pane)(**args)
		)
		parallel = Barrier(2, timeout=5)
		rename = self.local._rename

		def rename_together(source, dest):
			parallel.wait()
			rename(source, dest)

		with (
			patch.object(self.local, '_rename', side_effect=rename_together),
			patch.object(self.local, 'get_parallel_transfers', return_value=2),
			self._watch_save() as save,
		):
			DragAndDropListener(self.pane).on_files_dropped(
				[as_url(first), as_url(second)], as_url(self.destination), False
			)
		self.pane.run_command.assert_called_once_with('move', {
			'files': [as_url(first), as_url(second)],
			'dest_dir': as_url(self.destination),
		})
		save.assert_called_once()
		self._assert_labels({
			self.destination / first.name: 'red',
			self.destination / second.name: 'blue',
		})

	def test_complete_merge_keeps_destination_root_and_clears_overwrite(self) -> None:
		incoming = self.item('source/group/existing.txt')
		labelled = self.item('source/group/labelled.txt', 'yellow')
		existing = self.item('destination/group/existing.txt', 'red')
		set_colors([as_url(incoming.parent)], 'blue')
		set_colors([as_url(existing.parent)], 'green')
		self._conflict(existing, OverwriteChoice.OVERWRITE)
		self._move(incoming.parent)
		self.assertFalse(incoming.parent.exists())
		self.assertEqual('source/group/existing.txt', existing.read_text())
		self._assert_labels({
			existing.parent: 'green', existing.with_name(labelled.name): 'yellow'
		})
		self.assertIsNone(history.pop())

	def test_partial_merge_records_conflict_renamed_child_and_skips_one(self) -> None:
		incoming = self.item('source/group/a.txt', 'red')
		skipped = self.item('source/group/z.txt', 'yellow')
		existing = self.item('destination/group/a.txt', 'purple')
		other = self.item('destination/group/z.txt', 'orange')
		set_colors([as_url(incoming.parent)], 'blue')
		set_colors([as_url(existing.parent)], 'green')
		self._conflict(existing, OverwriteChoice.RENAME)
		self.dialog.expect_prompt(
			('Enter a new name for a.txt:', 'a (2).txt', 0, 5), 'changed.txt'
		)
		self._conflict(other, OverwriteChoice.SKIP)
		list_names = self.local.iterdir
		with patch.object(
			self.local, 'iterdir', side_effect=lambda path: sorted(list_names(path))
		):
			self._move(incoming.parent)
		renamed = existing.with_name('changed.txt')
		self.assertTrue(renamed.is_file())
		self.assertTrue(skipped.is_file())
		self._assert_labels({
			incoming.parent: 'blue', skipped: 'yellow', existing.parent: 'green',
			existing: 'purple', other: 'orange', renamed: 'red',
		})

	def test_successful_retry_moves_label_to_actual_conflict_target(self) -> None:
		source = self.item('source/report.txt', 'red')
		existing = self.item('destination/report.txt', 'blue')
		self._conflict(existing, OverwriteChoice.KEEP_BOTH)
		conflict_target = existing.with_name('report (2).txt')
		self.dialog.expect_alert((
			'Moving report.txt: 1 file failed.\n\n'
			'Error moving report.txt (permission denied).\n\nRetry it?',
			YES | NO, YES,
		), YES)
		rename = self.local._rename

		def rename_on_retry(src, dst):
			if perform.call_count == 1:
				raise OSError(13, 'permission denied')
			rename(src, dst)

		with patch.object(
			self.local, '_rename', side_effect=rename_on_retry
		) as perform:
			self._move(source)
		self.assertTrue(conflict_target.is_file())
		self._assert_labels({existing: 'blue', conflict_target: 'red'})

	def test_canceled_move_keeps_only_the_move_that_could_not_be_restored(self) -> None:
		first = self.item('source/first.txt', 'red')
		second = self.item('source/second.txt', 'green')
		third = self.item('source/third.txt', 'blue')
		first_target = self.destination / first.name
		second_target = self.destination / second.name
		self.dialog.expect_alert(
			(f'Could not move these files back:\n{second_target}',), YES
		)
		rename = self.local._rename

		def rename_and_cancel(src, dst):
			if src == as_url(second_target):
				raise PermissionError('Could not roll back')
			rename(src, dst)
			if src == as_url(second):
				self.dialog.canceled = True

		with patch.object(self.local, '_rename', side_effect=rename_and_cancel):
			self._move(first, second, third)
		self.assertTrue(first.is_file())
		self.assertFalse(first_target.exists())
		self.assertTrue(second_target.is_file())
		self.assertTrue(third.is_file())
		self._assert_labels({first: 'red', second_target: 'green', third: 'blue'})

	def test_later_move_error_restores_completed_move_labels(self) -> None:
		first = self.item('source/first.txt', 'red')
		second = self.item('source/second.txt', 'blue')
		rename = self.local._rename

		def rename_or_error(src, dst):
			if src == as_url(second):
				raise RuntimeError('Test worker error')
			rename(src, dst)

		with (
			patch.object(self.local, '_rename', side_effect=rename_or_error),
			self._watch_save() as save,
			self.assertRaisesRegex(RuntimeError, 'Test worker error'),
		):
			self._move(first, second)
		self.assertTrue(first.is_file())
		self.assertTrue(second.is_file())
		save.assert_not_called()
		self._assert_labels({first: 'red', second: 'blue'})

	def test_rollback_of_overwrite_clears_the_destroyed_destination_label(self) -> None:
		incoming = self.item('source/first.txt', 'red')
		second = self.item('source/second.txt', 'blue')
		existing = self.item('destination/first.txt', 'green')
		self._conflict(existing, OverwriteChoice.OVERWRITE)
		rename = self.local._rename

		def rename_or_error(src, dst):
			if src == as_url(second):
				raise RuntimeError('Test worker error')
			rename(src, dst)

		with (
			patch.object(self.local, '_rename', side_effect=rename_or_error),
			self.assertRaisesRegex(RuntimeError, 'Test worker error'),
		):
			self._move(incoming, second)
		self.assertTrue(incoming.is_file())
		self.assertFalse(existing.exists())
		self._assert_labels({incoming: 'red', second: 'blue'})

	def test_move_between_devices_keeps_destination_directory_label(self) -> None:
		child = self.item('source/group/file.txt', 'red')
		root = child.parent
		set_colors([as_url(root)], 'blue')
		def prepare_by_copying(src, dst):
			return self.local._prepare_move(src, dst, use_rename=False)

		with patch.object(self.local, 'prepare_move', side_effect=prepare_by_copying):
			self._move(root)
		target = self.destination / root.name
		self.assertFalse(root.exists())
		self.assertTrue((target / child.name).is_file())
		self._assert_labels({target: 'blue', target / child.name: 'red'})

	def test_streamed_move_carries_folder_and_file_labels_between_schemes(self) -> None:
		mirror = _MirrorFileSystem()
		self.fs.add_child(mirror.scheme, mirror)
		child = self.item('source/group/file.txt', 'red')
		root = child.parent
		set_colors([as_url(root)], 'blue')

		Move(self.pane)([as_url(root)], as_url(self.destination, mirror.scheme))

		target = self.destination / root.name
		self.assertFalse(root.exists())
		self.assertTrue((target / child.name).is_file())
		self._assert_labels({
			as_url(target, mirror.scheme): 'blue',
			as_url(target / child.name, mirror.scheme): 'red',
		})

	def test_save_failure_keeps_completed_rename_and_saved_labels(self) -> None:
		source = self.item('before.txt', 'red')
		target = source.with_name('after.txt')
		with (
			patch.object(self.config, 'save_json', side_effect=OSError('disk error')),
			patch('core.color_label_operations.show_alert') as alert,
		):
			rename_to(self.pane, as_url(source), target.name)
		alert.assert_called_once()
		self.assertIn('disk error', alert.call_args.args[0])
		self.assertTrue(target.is_file())
		self.assertFalse(source.exists())
		self.repaint.assert_not_called()
		self._assert_labels({source: 'red'})

	def test_rename_inside_archive_carries_label(self) -> None:
		archive, _zip_fs = self._archive_with_files('one.txt')
		source = join(archive, 'one.txt')
		set_colors([source], 'red')
		target = rename_to(self.pane, source, 'renamed.txt')
		self.assertTrue(self.fs.exists(target))
		self.assertFalse(self.fs.exists(source))
		self._assert_labels({target: 'red'})

	def test_archive_batch_applies_only_entries_removed_before_cancel(self) -> None:
		archive, zip_fs = self._archive_with_files('one.txt', 'two.txt')
		first, second = join(archive, 'one.txt'), join(archive, 'two.txt')
		set_colors([first], 'red')
		set_colors([second], 'green')
		prepare = zip_fs.prepare_move_batch

		def prepare_and_cancel_after_one(transfers):
			task, = prepare(transfers)
			check = task.check_canceled

			def check_entries():
				if (self.destination / 'one.txt').exists():
					raise Task.Canceled()
				check()

			task.check_canceled = check_entries
			return [task]

		with patch.object(
			zip_fs, 'prepare_move_batch', side_effect=prepare_and_cancel_after_one
		):
			Move(self.pane)([first, second], as_url(self.destination))
		self.assertFalse(self.fs.exists(first))
		self.assertTrue(self.fs.exists(second))
		self._assert_labels({self.destination / 'one.txt': 'red', second: 'green'})

	def _archive_with_files(self, *names: str) -> tuple[str, ZipFileSystem]:
		path = self.folder / 'source.zip'
		with ZipFile(path, 'w') as archive:
			for name in names:
				archive.writestr(name, name)
		zip_fs = ZipFileSystem(self.fs, {'.zip'})
		self.fs.add_child(zip_fs.scheme, zip_fs)
		return as_url(path, zip_fs.scheme), zip_fs

	def _watch_save(self):
		return patch.object(self.config, 'save_json', wraps=self.config.save_json)

	def _conflict(self, target: Path, choice: OverwriteChoice) -> None:
		self.dialog.expect_overwrite(
			f'{target.name} exists. Do you want to overwrite it?', choice
		)

	def _move(self, *sources: Path) -> None:
		urls = [as_url(source) for source in sources]
		Move(self.pane)(urls, as_url(self.destination))
		self.dialog.verify_expected_dialogs_were_shown()


class _ShellItem:
	def __init__(self, path: str | Path) -> None:
		self.path = str(path)

	def GetDisplayName(self, _kind: int) -> str:
		return self.path


class _ShellOperation:
	"""Queue shell calls and let each test drive the per-item callbacks."""

	def __init__(self, perform, aborted: bool) -> None:
		self._perform = perform
		self._aborted = aborted
		self.sink = None
		self.moves = []
		self.renames = []

	def Advise(self, sink) -> int:
		self.sink = sink
		return 1

	def Unadvise(self, _cookie: int) -> None:
		self.sink = None

	def SetOperationFlags(self, _flags: int) -> None:
		pass

	def MoveItem(self, source, destination, name) -> None:
		self.moves.append((source, destination, name))

	def RenameItem(self, source, name) -> None:
		self.renames.append((source, name))

	def PerformOperations(self) -> None:
		self._perform(self)

	def GetAnyOperationsAborted(self) -> bool:
		return self._aborted

	def move_item(self, src, dest, name, actual_name=None) -> None:
		from win32com.shell import shellcon

		self.before_move(src, dest, name)
		target = Path(dest.path) / (actual_name or name or Path(src.path).name)
		replace(src.path, target)
		self.after_move(
			src, dest, target.name, shellcon.COPYENGINE_S_DONT_PROCESS_CHILDREN, target
		)

	def before_move(self, src, dest, name) -> None:
		if self.sink is not None:
			self.sink.PreMoveItem(0, src, dest, name)

	def after_move(self, src, dest, name, result, target=None) -> None:
		if self.sink is not None:
			item = _ShellItem(target) if target is not None else None
			self.sink.PostMoveItem(0, src, dest, name, result, item)


@skipUnless(PLATFORM == 'Windows', 'Uses the Windows shell API')
class ElevatedColorLabelFileOpsTest(ColorLabelCommandTestCase):
	def setUp(self) -> None:
		super().setUp()
		self.enterContext(patch('core.commands.rename.move_comments'))
		self.enterContext(patch('core.commands.transfer.move_comments'))
		self.enterContext(patch('core.elevation.needs_elevation', return_value=True))
		self.enterContext(patch(
			'core.commands.transfer.run_queued', side_effect=lambda title, run: run()
		))
		self.enterContext(patch(
			'core.commands.transfer.is_confirm_enabled', return_value=False
		))
		self.enterContext(patch('fman.show_status_message'))
		self.destination = self.folder / 'destination'
		self.destination.mkdir()

	def test_declined_uac_keeps_rename_label_and_cursor(self) -> None:
		from ctypes import c_int32
		from pythoncom import com_error
		from winerror import ERROR_CANCELLED

		source = self.item('source.txt', 'red')

		def decline(_op):
			raise com_error(c_int32(0x80070000 | ERROR_CANCELLED).value, 'Cancelled')

		self._use_shell(decline)
		with self._watch_save() as save:
			self.assertIsNone(rename_to(self.pane, as_url(source), 'renamed.txt'))
		save.assert_not_called()
		self.pane.place_cursor_at.assert_not_called()
		self.assertIsNone(history.pop())
		self._assert_labels({source: 'red'})

	def test_shell_rename_uses_confirmed_name_for_a_tree(self) -> None:
		from win32com.shell import shellcon

		child = self.item('source/label.txt', 'blue')
		root = child.parent
		set_colors([as_url(root)], 'purple')
		target = self.folder / 'actual name'

		def rename(op):
			(item, name), = op.renames
			if op.sink is not None:
				op.sink.PreRenameItem(0, item, name)
			root.rename(target)
			if op.sink is not None:
				op.sink.PostRenameItem(
					0, item, target.name, shellcon.COPYENGINE_S_DONT_PROCESS_CHILDREN,
					_ShellItem(target)
				)

		op = self._use_shell(rename)
		with self._watch_save() as save:
			result = rename_to(self.pane, as_url(root), 'asked')
		self.assertEqual(as_url(target), result)
		save.assert_called_once()
		self.pane.place_cursor_at.assert_called_once_with(as_url(target))
		self.assertIsNone(op.sink)
		self._assert_labels({target: 'purple', target / child.name: 'blue'})

	def test_shell_cancel_keeps_labels_even_when_requested_target_exists(self) -> None:
		source = self.item('source.txt', 'red')
		target = self.item('destination/source.txt', 'green')
		self._use_shell(lambda _op: None, aborted=True)
		with self._watch_save() as save:
			self._move(source)
		save.assert_not_called()
		self.repaint.assert_not_called()
		self._assert_labels({source: 'red', target: 'green'})

	def test_partial_move_uses_actual_names_and_clears_an_overwrite(self) -> None:
		from win32com.shell import shellcon

		first = self.item('first.txt', 'blue')
		conflict = self.item('destination/first.txt', 'green')
		second = self.item('second.txt')
		self.item('destination/second.txt', 'orange')
		third = self.item('third.txt', 'purple')
		skipped = self.item('destination/third.txt', 'yellow')
		renamed = self.destination / 'first (2).txt'

		def move_and_cancel(op):
			op.move_item(*op.moves[0], actual_name=renamed.name)
			op.move_item(*op.moves[1])
			src, dest, name = op.moves[2]
			op.before_move(src, dest, name)
			op.after_move(
				src, dest, name, shellcon.COPYENGINE_S_USER_IGNORED, skipped
			)

		op = self._use_shell(move_and_cancel, aborted=True)
		with self._watch_save() as save:
			self._move(first, second, third)
		save.assert_called_once()
		self.assertEqual(2, self.repaint.call_count)
		self.assertIsNone(op.sink)
		self._assert_labels({
			renamed: 'blue', conflict: 'green', third: 'purple', skipped: 'yellow'
		})

	def test_completed_children_survive_a_shell_error_during_merge(self) -> None:
		from pythoncom import com_error
		from win32com.shell import shellcon

		moved = self.item('source/moved.txt', 'blue')
		kept = self.item('source/kept.txt', 'red')
		existing = self.item('destination/source/moved.txt', 'orange')
		root, dest_root = moved.parent, existing.parent
		set_colors([as_url(root)], 'purple')
		set_colors([as_url(dest_root)], 'green')

		def move_then_fail(op):
			src, dest, name = op.moves[0]
			op.before_move(src, dest, name)
			op.after_move(
				src, dest, root.name, shellcon.COPYENGINE_S_NOT_HANDLED, dest_root
			)
			op.move_item(_ShellItem(moved), _ShellItem(dest_root), None)
			raise com_error(shellcon.COPYENGINE_E_DISK_FULL, 'Disk full')

		op = self._use_shell(move_then_fail)
		with self._watch_save() as save, self.assertRaises(OSError):
			self._move(root)
		save.assert_called_once()
		self.assertIsNone(op.sink)
		self._assert_labels({
			root: 'purple', dest_root: 'green', kept: 'red', existing: 'blue'
		})

	def test_completed_merge_keeps_the_existing_folder_label(self) -> None:
		from win32com.shell import shellcon

		child = self.item('source/child.txt', 'orange')
		root = child.parent
		target = self.destination / root.name
		target.mkdir()
		set_colors([as_url(root)], 'purple')
		set_colors([as_url(target)], 'green')

		def merge(op):
			src, dest, name = op.moves[0]
			op.before_move(src, dest, name)
			op.after_move(
				src, dest, root.name, shellcon.COPYENGINE_S_NOT_HANDLED, target
			)
			op.move_item(_ShellItem(child), _ShellItem(target), None)
			root.rmdir()

		self._use_shell(merge)
		with self._watch_save() as save:
			self._move(root)
		save.assert_called_once()
		self._assert_labels({target: 'green', target / child.name: 'orange'})

	def _use_shell(self, perform, aborted: bool = False) -> _ShellOperation:
		op = _ShellOperation(perform, aborted)
		self.enterContext(patch('pythoncom.CoCreateInstance', return_value=op))
		self.enterContext(patch(
			'pythoncom.WrapObject', side_effect=lambda sink, _iid: sink
		))
		self.enterContext(patch(
			'win32com.shell.shell.SHCreateItemFromParsingName',
			side_effect=lambda path, *_: _ShellItem(path)
		))
		return op

	def _watch_save(self):
		return patch.object(self.config, 'save_json', wraps=self.config.save_json)

	def _move(self, *sources: Path) -> None:
		Move(self.pane)([as_url(path) for path in sources], as_url(self.destination))
