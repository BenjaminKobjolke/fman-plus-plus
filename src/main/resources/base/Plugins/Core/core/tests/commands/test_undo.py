from core.undo_history import CopyRecord, MoveRecord, RenameRecord, TrashRecord, history
from core.commands.tabs import CloseTab, ReopenClosedTab
from core.commands.undo import Undo
from core.tests.commands.test_tabs import _TabsPane
from fman import DirectoryPane, Task
from fman.impl.pane_tabs import TabState
from unittest import TestCase
from unittest.mock import ANY, MagicMock, patch

import sys


class UndoTest(TestCase):
	def setUp(self):
		history.clear()
		self.pane = MagicMock(spec=DirectoryPane)
		self.enterContext(patch(
			'core.color_label_results.load_colors', return_value={}
		))

	def tearDown(self):
		history.clear()

	def _undo(self, record=None):
		if record is not None:
			history.record(record)
		return Undo(self.pane)

	def test_empty_history_reports_nothing_to_undo(self):
		with patch('core.commands.undo.show_alert') as alert:
			self._undo()()
		alert.assert_called_once_with('Nothing to undo.')

	def test_undo_close_reopens_tab_at_its_old_index_with_folder_state(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.tabs.open_after_active(TabState('file:///c'))
		pane.tabs.activate(1)
		pane.path = 'file:///b'
		pane._url = 'file:///b/file.txt'
		CloseTab(pane)()
		Undo(self.pane)()
		self.assertEqual(
			['file:///a', 'file:///b', 'file:///c'], pane.tabs.to_settings()
		)
		self.assertEqual(1, pane.tabs.active_index)
		self.assertEqual('file:///b', pane.path)
		self.assertEqual('file:///b/file.txt', pane.get_file_under_cursor())

	def test_undo_skips_tab_already_reopened_with_shortcut(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.path = 'file:///b'
		history.record(RenameRecord((('file:///old', 'file:///new'),)))
		CloseTab(pane)()
		ReopenClosedTab(pane)()
		with patch.object(Undo, '_undo_moves') as undo_moves:
			Undo(self.pane)()
		undo_moves.assert_called_once_with(
			RenameRecord((('file:///old', 'file:///new'),))
		)
		self.assertEqual(['file:///a', 'file:///b'], pane.tabs.to_settings())

	def test_undo_skips_more_stale_tab_closes_than_the_recursion_limit(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.path = 'file:///b'
		for _ in range(sys.getrecursionlimit() + 1):
			CloseTab(pane)()
			ReopenClosedTab(pane)()
		with patch('core.commands.undo.show_alert') as alert:
			Undo(self.pane)()
		alert.assert_called_once_with('Nothing to undo.')

	def test_undo_tab_close_reopens_it_in_the_pane_it_was_closed_in(self):
		other_pane = _TabsPane('file:///right/a')
		other_pane.tabs.open_after_active(TabState('file:///right/b'))
		other_pane.path = 'file:///right/b'
		CloseTab(other_pane)()
		Undo(self.pane)()
		self.assertEqual(
			['file:///right/a', 'file:///right/b'],
			other_pane.tabs.to_settings()
		)
		self.pane.set_path.assert_not_called()

	def test_trash_undo_is_not_supported_outside_windows(self):
		with patch('core.commands.undo.PLATFORM', 'Linux'), \
				patch('core.commands.undo.show_alert') as alert:
			self._undo(TrashRecord(('file:///a.txt',)))()
		alert.assert_called_once_with(
			'Restoring from the Trash is only supported on Windows and macOS. '
			'Nothing was restored.'
		)
		self.assertIsNone(history.pop())

	def test_windows_trash_restore_uses_recycle_bin_and_notifies_pane(self):
		self._assert_trash_restore('Windows')

	def test_mac_trash_restore_uses_its_trash_entries(self):
		self._assert_trash_restore('Mac')

	def _assert_trash_restore(self, platform):
		entry = object()
		with patch('core.commands.undo.PLATFORM', platform), \
				patch(
					'core.commands.undo.find_entry', return_value=entry
				) as find, \
				patch(
					'core.commands.undo.restore_entry',
					side_effect=lambda _entry, on_restored: on_restored()
				) as restore, \
				patch('core.commands.undo.notify_file_added') as added:
			self._undo(TrashRecord(('file:///a.txt',)))()
		find.assert_called_once_with('file:///a.txt')
		restore.assert_called_once_with(entry, on_restored=ANY)
		added.assert_called_once_with('file:///a.txt')
		self.pane.place_cursor_at.assert_called_once_with('file:///a.txt')

	def test_trash_restore_aggregates_failures(self):
		with patch('core.commands.undo.PLATFORM', 'Windows'), \
				patch(
					'core.commands.undo.find_entry',
					side_effect=[object(), None]
				), \
				patch(
					'core.commands.undo.restore_entry',
					side_effect=FileExistsError('original file exists')
				), \
				patch('core.commands.undo.show_alert') as alert:
			self._undo(TrashRecord(('file:///a.txt', 'file:///b.txt')))()
		self.assertIn('a.txt', alert.call_args.args[0])
		self.assertIn('b.txt', alert.call_args.args[0])

	def test_mac_names_the_trash_for_a_missing_entry(self):
		with patch('core.commands.undo.PLATFORM', 'Mac'), \
				patch('core.commands.undo.find_entry', return_value=None), \
				patch('core.commands.undo.show_alert') as alert:
			self._undo(TrashRecord(('file:///a.txt',)))()
		self.assertIn('a.txt: Not found in the Trash', alert.call_args.args[0])

	def test_move_skips_when_original_path_has_another_file(self):
		pair = ('file:///old/a.txt', 'file:///new/a.txt')
		with patch(
			'core.commands.undo.exists', side_effect=lambda url: url == pair[0]
		), \
				patch('core.commands.undo.samefile', return_value=False), \
				patch('core.commands.undo.prepare_move') as move, \
				patch('core.commands.undo.show_alert') as alert:
			self._undo(MoveRecord((pair,)))()
		move.assert_not_called()
		self.assertIn('occupied', alert.call_args.args[0])

	def test_case_only_rename_can_move_back_and_places_cursor(self):
		pair = ('file://C:/dir/Foo', 'file://C:/dir/foo')
		with patch('core.commands.undo.exists', return_value=True), \
				patch('core.commands.undo.samefile', return_value=True), \
				patch('core.commands.undo.elevation.move', return_value=False), \
				patch('core.commands.undo.prepare_move', return_value=[]) as move, \
				patch(
					'core.commands.undo.submit_task',
					side_effect=lambda task: task()
				):
			self._undo(RenameRecord((pair,)))()
		move.assert_called_once_with(pair[1], pair[0])
		self.pane.place_cursor_at.assert_called_once_with(pair[0])

	def test_copy_confirms_before_trashing_remaining_destinations(self):
		pair = ('file:///src/a.txt', 'file:///dest/a.txt')
		with patch('core.commands.undo.exists', return_value=True), \
				patch(
					'core.commands.undo.confirm_trash', return_value=True
				) as confirm, \
				patch('core.commands.undo.trash') as trash:
			self._undo(CopyRecord((pair,)))()
		confirm.assert_called_once_with([pair[1]])
		trash.assert_called_once_with([pair[1]], undoable=False, pane=self.pane)

	def test_declined_copy_confirmation_leaves_copy_in_place(self):
		pair = ('file:///src/a.txt', 'file:///dest/a.txt')
		with patch('core.commands.undo.exists', return_value=True), \
				patch('core.commands.undo.confirm_trash', return_value=False), \
				patch('core.commands.undo.trash') as trash:
			self._undo(CopyRecord((pair,)))()
		trash.assert_not_called()
		self.assertEqual(CopyRecord((pair,)), history.pop())

	def test_copy_undo_ignores_destinations_that_are_already_gone(self):
		pair = ('file:///src/a.txt', 'file:///dest/a.txt')
		with patch('core.commands.undo.exists', return_value=False), \
				patch('core.commands.undo.confirm_trash') as confirm:
			self._undo(CopyRecord((pair,)))()
		confirm.assert_not_called()

	def test_move_uses_elevation_for_protected_original_path(self):
		pair = ('file://C:/Program Files/a.txt', 'file:///dest/a.txt')
		with patch(
			'core.commands.undo.exists', side_effect=lambda url: url == pair[1]
		), \
				patch(
					'core.commands.undo.elevation.move', return_value=True
				) as elevated, \
				patch('core.commands.undo.prepare_move') as move:
			self._undo(MoveRecord((pair,)))()
		elevated.assert_called_once_with(
			[pair[1]], 'file://C:/Program Files', 'a.txt', on_completed=ANY
		)
		move.assert_not_called()

	def test_move_back_failure_is_reported_without_moving_cursor(self):
		pair = ('file:///old/a.txt', 'file:///new/a.txt')
		def fail_move():
			raise OSError('disk unavailable')
		with patch(
			'core.commands.undo.exists', side_effect=lambda url: url == pair[1]
		), \
				patch('core.commands.undo.elevation.move', return_value=False), \
				patch(
					'core.commands.undo.prepare_move',
					return_value=[Task('Moving', fn=fail_move)]
				), \
				patch(
					'core.commands.undo.submit_task', side_effect=lambda task: task()
				), \
				patch('core.commands.undo.show_alert') as alert:
			self._undo(MoveRecord((pair,)))()
		self.assertIn('disk unavailable', alert.call_args.args[0])
		self.pane.place_cursor_at.assert_not_called()

