from core.commands.transfer import Copy, Move, Symlink, _TreeCommand, \
	drop_command, _from_human_readable, get_dest_suggestion
from core.undo_history import CopyRecord, MoveRecord, history
from core.tests import StubUI
from core.util import filenotfounderror
from fman import OK, YES, NO, PLATFORM
from fman.url import join, as_human_readable, as_url
from fman.impl.transfer_summary import TransferSummary
from unittest import TestCase
from unittest.mock import Mock, patch

import os
import os.path

class DropCommandTest(TestCase):
	def test_uses_copy_move_flag_for_matching_schemes(self):
		files = ['file:///source.txt']
		dest_dir = 'file:///destination'
		self.assertEqual('move', drop_command(files, dest_dir, False))
		self.assertEqual('copy', drop_command(files, dest_dir, True))
	def test_different_schemes_always_copy(self):
		self.assertEqual(
			'copy', drop_command(['zip:///archive/source.txt'], 'file:///dest', False)
		)
	def test_mixed_source_schemes_always_copy(self):
		files = ['file:///source.txt', 'zip:///archive/other.txt']
		self.assertEqual('copy', drop_command(files, 'file:///dest', False))

class ConfirmTreeOperationTest(TestCase):

	class FileSystem:
		def __init__(self, files, case_sensitive=PLATFORM == 'Linux'):
			self._files = files
			self._case_sensitive = case_sensitive

		def exists(self, url):
			try:
				self._get(url)
			except KeyError:
				return False
			return True

		def is_dir(self, url):
			try:
				file_info = self._get(url)
			except KeyError:
				raise filenotfounderror(url) from None
			return file_info['is_dir']

		def samefile(self, url1, url2):
			if not self._case_sensitive:
				url1 = url1.lower()
				url2 = url2.lower()
			return url1 == url2

		def iterdir(self, url):
			prefix = url.rstrip('/') + '/'
			return [
				path[len(prefix):] for path in self._files
				if path.startswith(prefix) and '/' not in path[len(prefix):]
			]

		def _get(self, url):
			dict_ = self._files
			if not self._case_sensitive:
				dict_ = {k.lower(): v for k, v in self._files.items()}
				url = url.lower()
			return dict_[url]

	def test_no_files(self):
		self._expect_alert(('No file is selected!',), answer=OK)
		self._check([], None)
	def test_completion_lists_the_destination_directory(self):
		self._fs._files[join(self._dest, 'alpha')] = {'is_dir': True}
		class UI:
			def show_input(_, *args, **kwargs):
				self.completion = kwargs['get_completions']
				return 'a'
		ui = UI()
		Move._confirm_tree_operation([self._a_txt], self._dest, ui, self._fs)
		self.assertEqual(['alpha' + os.sep], self.completion('a'))
	def test_one_file(self):
		self._expect_prompt(self._prompt('a.txt', 0, 1), 'a.txt')
		self._check([self._a_txt], (self._dest, 'a.txt'))
	def test_one_file_renamed(self):
		self._expect_prompt(self._prompt('a.txt', 0, 1), 'z.txt')
		self._check([self._a_txt], (self._dest, 'z.txt'))
	def test_one_dir(self):
		self._expect_prompt(self._prompt('a', 0, None), 'a')
		self._check([self._a], (self._dest, 'a'))
	def test_one_dir_existing_in_dest(self):
		self._fs._files[join(self._dest, 'a')] = {'is_dir': True}
		self._expect_prompt(self._prompt('a', 0, None), 'a')
		self._check([self._a], (self._dest, None))
	def test_one_dir_into_itself(self):
		self._expect_prompt(self._prompt('a', 0, None, self._a), 'a')
		self._expect_alert(('You cannot move a file to itself!',), answer=OK)
		self._check([self._a], None, dest_dir=self._a)
	def test_rename_dir_to_uppercase(self):
		self._expect_prompt(
			self._prompt('a', 0, None, self._src), 'A'
		)
		self._check([self._a], (self._src, 'A'), dest_dir=self._src)
	def test_two_files(self):
		dest_path = as_human_readable(self._dest)
		self._expect_prompt(
			('Move 2 files to', dest_path, 0, None), dest_path
		)
		self._check([self._a_txt, self._b_txt], (self._dest, None))
	def test_into_subfolder(self):
		sub = join(self._dest, 'sub')
		self._fs._files[sub] = {'is_dir': True}
		self._expect_prompt(self._prompt('a.txt', 0, 1), 'sub')
		self._check([self._a_txt], (sub, None))
	def test_overwrite_single_file(self):
		self._fs._files[join(self._dest, 'a.txt')] = {'is_dir': False}
		self._expect_prompt(self._prompt('a.txt', 0, 1), 'a.txt')
		self._check([self._a_txt], (self._dest, 'a.txt'))
	def test_multiple_files_over_one(self):
		dest_url = join(self._dest, 'a.txt')
		self._fs._files[dest_url] = {'is_dir': False}
		dest_path = as_human_readable(dest_url)
		self._expect_prompt(
			('Move 2 files to', as_human_readable(self._dest), 0, None),
			dest_path
		)
		self._expect_alert(
			('You cannot move multiple files to a single file!',), answer=OK
		)
		self._check([self._a_txt, self._b_txt], None)
	def test_multiple_into_self(self):
		dest_path = as_human_readable(self._a)
		self._expect_prompt(
			('Move 2 files to', dest_path, 0, None), dest_path
		)
		self._expect_alert(('You cannot move a file to itself!',), answer=OK)
		self._check([self._a_txt, self._a], None, dest_dir=self._a)
	def test_absolute_destination(self):
		self._expect_prompt(
			self._prompt('a.txt', 0, 1),
			as_human_readable(join(self._src, 'z.txt'))
		)
		self._check([self._a_txt], (self._src, 'z.txt'))
	def test_multiple_files_nonexistent_dest(self):
		dest_url = join(self._dest, 'dir')
		dest_path = as_human_readable(dest_url)
		self._expect_prompt(
			('Move 2 files to', as_human_readable(self._dest), 0, None),
			dest_path
		)
		self._expect_alert(
			('%s does not exist. Do you want to create it as a directory and '
			 'move the files there?' % dest_path, YES | NO, YES),
			answer=YES
		)
		self._check([self._a_txt, self._b_txt], (dest_url, None))
	def test_file_system_root(self):
		self._expect_prompt(
			self._prompt('a.txt', 0, 1, self._root), 'a.txt'
		)
		self._check([self._a_txt], (self._root, 'a.txt'), dest_dir=self._root)
	def test_different_scheme(self):
		self._expect_prompt(self._prompt('a.txt', 0, 1), 'a.txt')
		self._check(['zip:///dest.zip/a.txt'], (self._dest, 'a.txt'))
	def _prompt(self, name, sel_start, sel_end, dest_dir=None):
		message = 'Move "%s" to\n%s' % \
			(name, as_human_readable(dest_dir or self._dest))
		return message, name, sel_start, sel_end
	def _expect_alert(self, args, answer):
		self._ui.expect_alert(args, answer)
	def _expect_prompt(self, args, answer):
		self._ui.expect_prompt(args, answer)
	def _check(self, files, expected_result, dest_dir=None):
		if dest_dir is None:
			dest_dir = self._dest
		actual_result = Move._confirm_tree_operation(
			files, dest_dir, self._ui, self._fs
		)
		self._ui.verify_expected_dialogs_were_shown()
		self.assertEqual(expected_result, actual_result)
	def setUp(self):
		super().setUp()
		self._ui = StubUI(self)
		self._root = as_url('C:\\' if PLATFORM == 'Windows' else '/')
		self._src = join(self._root, 'src')
		self._dest = join(self._root, 'dest')
		self._a = join(self._root, 'src/a')
		self._a_txt = join(self._root, 'src/a.txt')
		self._b_txt = join(self._root, 'src/b.txt')
		self._fs = self.FileSystem({
			self._src: {'is_dir': True},
			self._dest: {'is_dir': True},
			self._a: {'is_dir': True},
			self._a_txt: {'is_dir': False},
			self._b_txt: {'is_dir': False},
		})


class TransferRecordingTest(TestCase):
	_SRC = 'file:///src/a.txt'
	_DEST = 'file:///dest/a.txt'

	def setUp(self):
		history.clear()

	def tearDown(self):
		history.clear()

	def test_move_records_a_successful_destination(self):
		with self._move_command(exists=[False, False, True, False]) as command:
			command(files=[self._SRC], dest_dir='file:///dest')
		self.assertEqual(MoveRecord(((self._SRC, self._DEST),)), history.pop())

	def test_copy_records_a_successful_destination(self):
		with self._copy_command(exists=[False, False, True]) as command:
			command(files=[self._SRC], dest_dir='file:///dest')
		self.assertEqual(CopyRecord(((self._SRC, self._DEST),)), history.pop())

	def test_copy_skips_a_destination_that_existed_before_the_operation(self):
		with self._copy_command(exists=[True, True]) as command:
			command(files=[self._SRC], dest_dir='file:///dest')
		self.assertIsNone(history.pop())

	def test_copy_does_not_create_an_existing_destination_directory(self):
		command = Copy(Mock())
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		command._call = Mock(return_value=None)
		with patch(
			'core.commands.transfer.fman.fs.exists', return_value=True
		), patch(
			'core.commands.transfer.makedirs'
		) as makedirs, patch(
			'core.commands.transfer.elevation.copy', return_value=False
		):
			command(files=[self._SRC], dest_dir='file:///dest')
		makedirs.assert_not_called()

	def test_copy_records_renamed_destination(self):
		self._assert_renamed_destination_is_recorded(Copy, CopyRecord)

	def test_move_records_renamed_destination(self):
		self._assert_renamed_destination_is_recorded(Move, MoveRecord)

	def _assert_renamed_destination_is_recorded(self, command_type, record_type):
		renamed_dest = 'file:///dest/a (2).txt'
		with self._command(
			command_type, exists=[False, False, True, False]
		) as command:
			command._call.return_value = Mock(
				renamed_dests={self._DEST: renamed_dest}
			)
			command(files=[self._SRC], dest_dir='file:///dest')
		self.assertEqual(
			record_type(((self._SRC, renamed_dest),)), history.pop()
		)

	def test_copy_from_selection_deselects_completed_item_when_enabled(self):
		pane = Mock()
		command = Copy(pane)
		command.get_chosen_files = Mock(return_value=[self._SRC])
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		with (
			patch('core.commands.transfer.fman.fs.exists', return_value=False),
			patch('core.commands.transfer.makedirs'),
			patch('core.commands.transfer.elevation.copy', return_value=False),
			patch('core.commands.transfer.deselect_after_transfer_enabled',
				  return_value=True),
			patch('core.commands.transfer.CopyFiles') as copy_files,
			patch('core.commands.transfer.submit_task'),
		):
			command(dest_dir='file:///dest')
		callback = copy_files.call_args.kwargs['on_files_done']
		callback([self._SRC])
		pane.deselect.assert_called_once_with([self._SRC])

	def test_explicit_files_do_not_deselect_selection(self):
		self._assert_copy_callback_is_none(files=[self._SRC], enabled=True)

	def test_disabled_setting_does_not_deselect_selection(self):
		self._assert_copy_callback_is_none(files=None, enabled=False)

	def _assert_copy_callback_is_none(self, files, enabled):
		pane = Mock()
		command = Copy(pane)
		command.get_chosen_files = Mock(return_value=[self._SRC])
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		with (
			patch('core.commands.transfer.fman.fs.exists', return_value=False),
			patch('core.commands.transfer.makedirs'),
			patch('core.commands.transfer.elevation.copy', return_value=False),
			patch('core.commands.transfer.deselect_after_transfer_enabled',
				  return_value=enabled),
			patch('core.commands.transfer.CopyFiles') as copy_files,
			patch('core.commands.transfer.submit_task'),
		):
			command(files=files, dest_dir='file:///dest')
		self.assertIsNone(copy_files.call_args.kwargs['on_files_done'])

	def test_symlink_operations_are_not_recorded(self):
		Symlink(Mock())._record_operation(
			((self._SRC, self._DEST),), set()
		)
		self.assertIsNone(history.pop())

	def _move_command(self, exists):
		return self._command(Move, exists)

	def _copy_command(self, exists):
		return self._command(Copy, exists)

	def _command(self, command_type, exists):
		command = command_type(Mock())
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		command._call = Mock(return_value=None)
		return _CommandContext(command, exists)


class QueuedTransferTest(TestCase):
	_SRC = 'file:///src/a.txt'
	_DEST = 'file:///dest/a.txt'

	def test_copy_and_move_skip_prompt_when_confirmation_is_disabled(self):
		for command_type in (Copy, Move):
			with self.subTest(command=command_type.__name__):
				command = command_type(Mock())
				command._confirm_tree_operation = Mock()
				with patch(
					'core.commands.transfer.is_confirm_enabled', return_value=False
				), patch('core.commands.transfer.run_queued') as run_queued:
					command(files=[self._SRC], dest_dir='file:///dest')
				command._confirm_tree_operation.assert_not_called()
				self.assertEqual(
					((self._SRC, self._DEST),), run_queued.call_args.args[1].args[-1]
				)

	def test_copy_and_move_keep_prompt_when_confirmation_is_enabled(self):
		for command_type in (Copy, Move):
			with self.subTest(command=command_type.__name__):
				command = command_type(Mock())
				command._confirm_tree_operation = Mock(
					return_value=('file:///dest', None)
				)
				with patch(
					'core.commands.transfer.is_confirm_enabled', return_value=True
				), patch('core.commands.transfer.run_queued'):
					command(files=[self._SRC], dest_dir='file:///dest')
				command._confirm_tree_operation.assert_called_once()

	def test_copy_summary_starts_when_queued_work_reaches_the_head(self):
		command = Copy(Mock())
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		command._call_elevated = Mock(return_value=False)
		command._record_operation = Mock()
		queued = []
		now = [0.0]
		def perform(files, dest_dir, dest_name):
			command._transfer_summary.add_selection(files[0], False)
			now[0] += 1.0
			return Mock(renamed_dests={})
		command._call = Mock(side_effect=perform)
		with (
			patch('core.commands.transfer.TransferSummary',
				side_effect=lambda verb: TransferSummary(
					verb, clock=lambda: now[0]
				)),
			patch('core.commands.transfer.run_queued',
				side_effect=lambda _title, callback: queued.append(callback)),
			patch('core.commands.transfer.fman.fs.exists', return_value=True),
			patch('core.commands.transfer.fman.show_status_message') as status,
		):
			command(files=[self._SRC], dest_dir='file:///dest')
			now[0] = 50.0
			queued[0]()

		status.assert_called_once_with('Copied 1 file in 1.0 s', timeout_secs=8)

	def test_copy_from_archive_uses_extracted_label(self):
		summary = Copy(Mock())._new_transfer_summary(
			['zip:///archive.zip/one.txt'], 'file:///destination'
		)
		summary.add_selection('zip:///archive.zip/one.txt', False)
		self.assertEqual('Extracted 1 file in 0.0 s', summary.finish())

	def test_symlink_keeps_prompt_when_confirmation_is_disabled(self):
		command = Symlink(Mock())
		command.get_chosen_files = Mock(return_value=[self._SRC])
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		with patch('core.commands.symlink.is_file_url', return_value=True), \
				patch(
					'core.commands.symlink.get_opposite_pane'
				) as opposite_pane, \
				patch(
					'core.commands.transfer.get_opposite_pane'
				) as transfer_opposite_pane, \
				patch(
					'core.commands.transfer.is_confirm_enabled', return_value=False
				) as enabled, \
				patch.object(command, '_run'):
			opposite_pane.return_value.get_path.return_value = 'file:///dest'
			transfer_opposite_pane.return_value.get_path.return_value = 'file:///dest'
			command.pane.get_path.return_value = 'file:///src'
			command()
		command._confirm_tree_operation.assert_called_once()
		enabled.assert_not_called()

	def setUp(self):
		history.clear()

	def tearDown(self):
		history.clear()

	def test_copy_defers_snapshot_submission_and_undo_until_its_turn(self):
		self._assert_queued_body(Copy, CopyRecord)

	def test_move_defers_snapshot_submission_and_undo_until_its_turn(self):
		self._assert_queued_body(Move, MoveRecord)

	def test_symlink_runs_directly(self):
		command = Symlink(Mock())
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		command._call = Mock()
		with (
			patch('core.commands.transfer.run_queued') as run_queued,
			patch('core.commands.transfer.fman.fs.exists', return_value=True),
		):
			_TreeCommand.__call__(
				command, files=[self._SRC], dest_dir='file:///dest'
			)
		run_queued.assert_not_called()
		command._call.assert_called_once_with(
			[self._SRC], 'file:///dest', None
		)

	def _assert_queued_body(self, command_type, record_type):
		command = command_type(Mock())
		command._confirm_tree_operation = Mock(
			return_value=('file:///dest', None)
		)
		queued = []
		operation = Mock(renamed_dests={})
		with (
			patch(
				'core.commands.transfer.run_queued',
				side_effect=lambda title, fn: queued.append((title, fn)) or True
			) as run_queued,
			patch('core.commands.transfer.fman.fs.exists',
				side_effect=[False, False, True, False]) as exists,
			patch('core.commands.transfer.makedirs') as makedirs,
			patch('core.commands.transfer.elevation.copy', return_value=False),
			patch('core.commands.transfer.elevation.move', return_value=False),
			patch('core.commands.transfer.CopyFiles', return_value=operation),
			patch('core.commands.transfer.MoveFiles', return_value=operation),
			patch('core.commands.transfer.submit_task') as submit_task,
		):
			command(files=[self._SRC], dest_dir='file:///dest')

			run_queued.assert_called_once()
			self.assertEqual(1, len(queued))
			verb = 'Copy' if command_type is Copy else 'Move'
			self.assertEqual(
				'%s "a.txt" to %s' % (
					verb, as_human_readable('file:///dest')
				), queued[0][0]
			)
			exists.assert_not_called()
			makedirs.assert_not_called()
			submit_task.assert_not_called()
			self.assertIsNone(history.pop())

			queued[0][1]()

		expected_exists_calls = 3 if command_type.__name__ == 'Copy' else 4
		self.assertEqual(expected_exists_calls, exists.call_count)
		submit_task.assert_called_once_with(operation)
		self.assertEqual(
			record_type(((self._SRC, self._DEST),)), history.pop()
		)


class _CommandContext:
	def __init__(self, command, exists):
		self._command = command
		self._exists = exists
	def __enter__(self):
		self._exists_patch = patch(
			'core.commands.transfer.fman.fs.exists',
			side_effect=self._exists
		)
		self._makedirs_patch = patch('core.commands.transfer.makedirs')
		self._exists_patch.start()
		self._makedirs_patch.start()
		return self._command
	def __exit__(self, *_):
		self._makedirs_patch.stop()
		self._exists_patch.stop()
		return False

class GetDestSuggestionTest(TestCase):
	def test_file(self):
		file_path = os.path.join(self._root, 'file.txt')
		selection_start = file_path.rindex(os.sep) + 1
		selection_end = selection_start + len('file')
		self.assertEqual(
			(file_path, selection_start, selection_end),
			get_dest_suggestion(as_url(file_path))
		)
	def test_dir(self):
		dir_path = os.path.join(self._root, 'dir')
		selection_start = dir_path.rindex(os.sep) + 1
		selection_end = None
		self.assertEqual(
			(dir_path, selection_start, selection_end),
			get_dest_suggestion(as_url(dir_path))
		)
	def setUp(self):
		super().setUp()
		self._root = 'C:\\' if PLATFORM == 'Windows' else '/'

class FromHumanReadableTest(TestCase):
	def test_no_src_dir(self):
		path = __file__
		dir_url = as_url(os.path.dirname(path))
		self.assertEqual(
			as_url(path),
			_from_human_readable(path, dir_url, None)
		)
