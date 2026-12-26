"Reconcile confirmed move results with the profile after real filesystem changes."
from pathlib import Path
from shutil import copyfile
from unittest.mock import patch

from core.color_label_operations import apply_moves
from core.color_label_results import MoveKind, MoveResult, snapshot_labels
from core.folder_colors import load_colors, set_colors
from core.settings import SETTINGS_FILE, save_setting
from core.tests.test_color_label_results import LabelProfileTestCase
from fman.url import as_url


def _move(
	source: Path, destination: Path, kind: MoveKind = MoveKind.ITEM
) -> MoveResult:
	source.replace(destination)
	return MoveResult(as_url(source), as_url(destination), kind)


class ColorLabelOperationsTest(LabelProfileTestCase):
	def assert_persisted_colors(self, expected: dict[str, str]) -> None:
		self.assertEqual(expected, load_colors())
		with patch('fman._get_plugin_support', return_value=self.reopen_profile()):
			self.assertEqual(expected, load_colors())

	def test_whole_tree_uses_actual_target_and_saves_once(self) -> None:
		child = self.item('work/résumé/café.txt', 'red')
		neighbour = self.item('work-backup/keep.txt', 'purple')
		root = self.folder / 'work'
		set_colors([as_url(root)], 'blue')
		snapshot = snapshot_labels([as_url(root)])
		dest = self.folder / 'work (2)'
		move = _move(root, dest, MoveKind.TREE)
		with patch.object(
			self.config, 'save_json', wraps=self.config.save_json
		) as save:
			self.assertTrue(apply_moves(snapshot, [move]))
		save.assert_called_once()
		self.assertTrue((dest / child.relative_to(root)).is_file())
		self.assert_persisted_colors({
			as_url(dest): 'blue',
			as_url(dest / child.relative_to(root)): 'red',
			as_url(neighbour): 'purple',
		})

	def test_merge_preserves_roots_and_moves_only_confirmed_children(self) -> None:
		moved = self.item('src/report.txt', 'red')
		kept = self.item('src/skipped.txt', 'yellow')
		child = self.item('src/nested/child.txt', 'orange')
		unrelated = self.item('dst/unrelated.txt', 'purple')
		src, dst = moved.parent, unrelated.parent
		set_colors([as_url(src)], 'blue')
		set_colors([as_url(dst)], 'green')
		snapshot = snapshot_labels([as_url(src)])
		target = dst / 'report (2).txt'
		moved_tree = dst / 'nested'
		results = [
			_move(moved, target), _move(child.parent, moved_tree, MoveKind.TREE)
		]
		self.assertTrue(apply_moves(snapshot, results))
		self.assertTrue(kept.is_file())
		self.assert_persisted_colors({
			as_url(src): 'blue', as_url(kept): 'yellow', as_url(dst): 'green',
			as_url(unrelated): 'purple', as_url(target): 'red',
			as_url(moved_tree / child.name): 'orange',
		})

	def test_completed_merge_keeps_destination_root_label(self) -> None:
		child = self.item('source/child.txt', 'orange')
		target = self.item('destination/untouched.txt', 'yellow')
		source, destination = child.parent, target.parent
		set_colors([as_url(source)], 'red')
		set_colors([as_url(destination)], 'purple')
		snapshot = snapshot_labels([as_url(source)])
		child_result = _move(child, destination / child.name)
		source.rmdir()
		root_result = MoveResult(as_url(source), as_url(destination), MoveKind.MERGE)
		self.assertTrue(apply_moves(snapshot, [child_result, root_result]))
		self.assert_persisted_colors({
			as_url(destination): 'purple', as_url(target): 'yellow',
			as_url(destination / child.name): 'orange',
		})

	def test_incoming_labels_win_and_unlabelled_replacements_clear(self) -> None:
		labelled = self.item('src/a.txt', 'red')
		unlabelled = self.item('src/b.txt')
		overwritten_a = self.item('dst/a.txt', 'blue')
		overwritten_b = self.item('dst/b.txt', 'orange')
		neighbour = self.item('dst/b.txt.old', 'yellow')
		snapshot = snapshot_labels([as_url(labelled), as_url(unlabelled)])
		results = [
			_move(labelled, overwritten_a, MoveKind.REPLACE_FILE),
			_move(unlabelled, overwritten_b, MoveKind.REPLACE_FILE),
		]
		self.assertTrue(apply_moves(snapshot, results))
		self.assertEqual('src/b.txt', overwritten_b.read_text(encoding='utf-8'))
		self.assert_persisted_colors({
			as_url(overwritten_a): 'red', as_url(neighbour): 'yellow',
		})

	def test_file_case_only_rename_keeps_the_actual_spelling(self) -> None:
		item = self.item('src/Report.txt', 'blue')
		neighbour = self.item('src/Report.txt.old', 'green')
		snapshot = snapshot_labels([as_url(item)])
		staging = item.with_suffix('.tmp')
		dest = item.with_name('report.txt')
		item.rename(staging)
		staging.rename(dest)
		self.assertTrue(apply_moves(snapshot, [MoveResult(as_url(item), as_url(dest))]))
		self.assert_persisted_colors({as_url(dest): 'blue', as_url(neighbour): 'green'})

	def test_windows_case_mapping_uses_actual_parent_and_child_spelling(self) -> None:
		item = self.item('source/Café.txt')
		src = item.parent
		dest = self.folder / 'SOURCE'
		alias = as_url(src.with_name('Source'))
		set_colors([alias], 'purple')
		set_colors([f'{alias}/{item.name}'], 'blue')
		with patch('core.color_label_results.PLATFORM', 'Windows'):
			snapshot = snapshot_labels([as_url(src)])
			staging = src.with_name('staging')
			src.rename(staging)
			staging.rename(dest)
			result = MoveResult(as_url(src), as_url(dest), MoveKind.TREE)
			self.assertTrue(apply_moves(snapshot, [result]))
		self.assert_persisted_colors({
			as_url(dest): 'purple', as_url(dest / item.name): 'blue',
		})

	def test_non_windows_paths_keep_case_and_schemes_distinct(self) -> None:
		source = self.item('source/Café.txt', 'blue')
		other_scheme = as_url(source, scheme='custom://')
		other_case = as_url(source.with_name('CAFÉ.txt'))
		set_colors([other_scheme, other_case], 'red')
		with patch('core.color_label_results.PLATFORM', 'Linux'):
			snapshot = snapshot_labels([as_url(source)])
			dest = self.folder / 'target.txt'
			self.assertTrue(apply_moves(snapshot, [_move(source, dest)]))
		self.assert_persisted_colors({
			as_url(dest): 'blue', other_scheme: 'red', other_case: 'red',
		})

	def test_label_edits_after_snapshot_are_preserved(self) -> None:
		changed = self.item('source/changed.txt', 'red')
		cleared = self.item('source/cleared.txt', 'blue')
		unrelated = self.item('unrelated.txt')
		root = changed.parent
		snapshot = snapshot_labels([as_url(root)])
		set_colors([as_url(changed)], 'orange')
		set_colors([as_url(cleared)], None)
		set_colors([as_url(unrelated)], 'green')
		dest = self.folder / 'destination'
		self.assertTrue(apply_moves(snapshot, [_move(root, dest, MoveKind.TREE)]))
		self.assert_persisted_colors({
			as_url(dest / changed.name): 'orange', as_url(unrelated): 'green',
		})

	def test_copy_and_rolled_back_move_do_not_write_labels(self) -> None:
		source = self.item('src/source.txt', 'red')
		target = self.item('dst/replaced.txt', 'green')
		rolled_back = source.parent / 'temporary.txt'
		snapshot = snapshot_labels([as_url(source)])
		copyfile(source, target)
		source.rename(rolled_back)
		rolled_back.rename(source)
		with patch.object(
			self.config, 'save_json', wraps=self.config.save_json
		) as save:
			self.assertFalse(apply_moves(snapshot, []))
		save.assert_not_called()
		self.assert_persisted_colors({as_url(source): 'red', as_url(target): 'green'})

	def test_moving_a_symlink_keeps_its_label_separate_from_its_target(self) -> None:
		target = self.item('target/child.txt', 'green')
		source = self.folder / 'link'
		try:
			source.symlink_to(target.parent, target_is_directory=True)
		except OSError as error:
			self.skipTest(f'Cannot create a directory symlink: {error}')
		set_colors([as_url(source)], 'orange')
		snapshot = snapshot_labels([as_url(source)])
		dest = self.folder / 'new-link'
		self.assertTrue(apply_moves(snapshot, [_move(source, dest)]))
		self.assertTrue(dest.is_symlink())
		self.assert_persisted_colors({as_url(dest): 'orange', as_url(target): 'green'})

	def test_collision_uses_each_original_label_before_updating_any_key(self) -> None:
		first = self.item('first', 'yellow')
		second = self.item('second', 'green')
		third = self.folder / 'third'
		snapshot = snapshot_labels([as_url(first), as_url(second)])
		results = [_move(second, third), _move(first, second)]
		self.assertTrue(apply_moves(snapshot, results))
		self.assert_persisted_colors({as_url(second): 'yellow', as_url(third): 'green'})

	def test_swap_through_a_temporary_name_keeps_both_labels(self) -> None:
		first = self.item('first.txt', 'red')
		second = self.item('second.txt', 'blue')
		staging = first.with_suffix('.tmp')
		snapshot = snapshot_labels([as_url(first), as_url(second)])
		moves = [_move(first, staging), _move(second, first), _move(staging, second)]

		self.assertTrue(apply_moves(snapshot, moves))

		self.assert_persisted_colors({as_url(first): 'blue', as_url(second): 'red'})

	def test_tree_through_a_temporary_name_keeps_root_and_child_labels(self) -> None:
		child = self.item('work/nested/child.txt', 'red')
		root = self.folder / 'work'
		set_colors([as_url(root), as_url(child.parent)], 'blue')
		snapshot = snapshot_labels([as_url(root)])
		staging = root.with_name('staging')
		dest = root.with_name('finished')
		moves = [
			_move(root, staging, MoveKind.TREE),
			_move(staging, dest, MoveKind.TREE),
		]

		self.assertTrue(apply_moves(snapshot, moves))

		self.assert_persisted_colors({
			as_url(dest): 'blue',
			as_url(dest / child.parent.relative_to(root)): 'blue',
			as_url(dest / child.relative_to(root)): 'red',
		})

	def test_last_confirmed_replacement_can_clear_an_incoming_label(self) -> None:
		labelled = self.item('src1/report.txt', 'red')
		unlabelled = self.item('src2/report.txt')
		dest = self.item('dst/report.txt', 'blue')
		snapshot = snapshot_labels([as_url(labelled), as_url(unlabelled)])
		results = [
			_move(labelled, dest, MoveKind.REPLACE_FILE),
			_move(unlabelled, dest, MoveKind.REPLACE_FILE),
		]
		self.assertTrue(apply_moves(snapshot, results))
		self.assert_persisted_colors({})
		self.assertEqual('src2/report.txt', dest.read_text(encoding='utf-8'))

	def test_different_merge_child_destinations_use_each_confirmed_result(self) -> None:
		retried = self.item('source/first.txt', 'red')
		restored = self.item('source/second.txt', 'blue')
		remaining = self.item('source/third.txt', 'yellow')
		destination = self.folder / 'destination'
		destination.mkdir()
		snapshot = snapshot_labels([as_url(retried.parent)])

		restored_dest = destination / restored.name
		restored.rename(restored_dest)
		restored_dest.rename(restored)
		# Only successes that survived rollback are passed to the label store.
		renamed_dest = destination / 'first (2).txt'
		remaining_dest = destination / remaining.name
		results = [_move(retried, renamed_dest), _move(remaining, remaining_dest)]
		self.assertTrue(apply_moves(snapshot, results))
		self.assert_persisted_colors({
			as_url(renamed_dest): 'red', as_url(restored): 'blue',
			as_url(remaining_dest): 'yellow',
		})

	def test_save_failure_keeps_previous_profile_and_filesystem_success(self) -> None:
		source = self.item('src/record.txt', 'blue')
		dest = self.folder / 'renamed.txt'
		save_setting(SETTINGS_FILE, 'other_setting', True)
		snapshot = snapshot_labels([as_url(source)])
		result = _move(source, dest)
		with (
			patch('fman.impl.plugins.config.replace', side_effect=PermissionError),
			patch('core.color_label_operations.show_alert') as alert,
		):
			self.assertFalse(apply_moves(snapshot, [result]))
		alert.assert_called_once()
		self.assertIn('colour', alert.call_args.args[0])
		self.assert_persisted_colors({as_url(source): 'blue'})
		self.assertTrue(self.config.load_json(SETTINGS_FILE)['other_setting'])
		self.assertFalse(source.exists())
		self.assertEqual('src/record.txt', dest.read_text(encoding='utf-8'))
