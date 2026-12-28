"""Exercise the Describe changes command with a fake fman account client."""

import core.commands.describe_changes as commands
from core import text_history
from core.change_runner import ApplyChangesResult
from core.describe_changes_dialog import ApplyDescribedChanges, RefineDescribedChanges
from core.described_changes import (
	ChangeOperation, ChangeOperationType, DescribeChangesRequest, DescribedChanges,
)
from core.fman_api import FmanApiAuthError, FmanApiClient, FmanApiError
from core.tests.commands import FakeWindow
from datetime import datetime
from fman import DirectoryPane, NO, Task, YES
from fman.url import as_url
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch


class DescribeChangesCommandTest(TestCase):
	def setUp(self) -> None:
		self.root = Path(self.enterContext(TemporaryDirectory()))
		self.folder = self.root / 'selected-folder'
		self.folder.mkdir()
		self.other_folder = self.root / 'other-folder'
		self.other_folder.mkdir()
		self.pane = Mock(spec=DirectoryPane)
		self.other_pane = Mock(spec=DirectoryPane)
		self.pane.window = FakeWindow([self.pane, self.other_pane])
		self.pane.get_path.return_value = as_url(self.folder)
		self.other_pane.get_path.return_value = as_url(self.other_folder)
		self._select('a.txt')
		self.client = Mock(spec=FmanApiClient)
		self.client.start_describe_changes.return_value = 19
		self.client.get_described_changes.return_value = DescribedChanges((), None)
		self.command = commands.DescribeChanges(self.pane)
		self.alert = self._patch('show_alert')
		self.status = self._patch('show_status_message')
		self.input = self._patch('show_input', return_value='Rename the files')
		self.history = self.enterContext(
			patch.object(text_history, 'get_setting', return_value=[])
		)
		self.save_history = self.enterContext(
			patch.object(text_history, 'save_setting')
		)
		self.enterContext(patch('fman.impl.incognito._enabled', False))
		self.signed_in = self._patch('is_signed_in', return_value=True)
		self.signed_in_client = self._patch(
			'signed_in_client', return_value=self.client
		)
		self.clear_token = self._patch('clear_token')
		self.preview = self._patch('show_describe_changes_dialog', return_value=None)
		self.runner = self._patch('apply_changes', return_value=ApplyChangesResult())
		self.submit = self._patch('submit_task', side_effect=lambda task: task())
		self._patch('is_dir', side_effect=lambda url: url.endswith('/folder'))
		self.query = self._patch('query', return_value=None)
		self.now = self._patch('datetime', spec=datetime)
		self.now.now.return_value = datetime(2026, 12, 26, 14, 3, 11)
		self.elapsed = 0
		self._patch('monotonic', side_effect=lambda: self.elapsed)
		self.sleep = self._patch('sleep', side_effect=self._advance_time)

	def test_visibility_and_alias(self) -> None:
		self.assertIn('Describe changes', self.command.aliases)
		self.assertTrue(self.command.is_visible())
		self.signed_in.return_value = False
		self.assertFalse(self.command.is_visible())

	def test_non_local_pane_stops_before_prompt(self) -> None:
		self.pane.get_path.return_value = 'zip://archive.zip'
		self.command()
		self.alert.assert_called_once_with(
			'Describe changes works in local folders only.'
		)
		self.input.assert_not_called()
		self.signed_in_client.assert_not_called()

	def test_declining_all_files_stops(self) -> None:
		self.pane.get_selected_files.return_value = []
		self.alert.return_value = NO
		self.command()
		self.assertEqual(
			self.alert.call_args.args,
			('No files selected. Use all files in this folder?', YES | NO, NO),
		)
		self.pane.select_all.assert_not_called()
		self.input.assert_not_called()

	def test_uses_the_panes_selection_after_select_all(self) -> None:
		self.pane.get_selected_files.side_effect = [[], [as_url(self.folder / 'a.txt')]]
		self.alert.return_value = YES
		self.command()
		self.pane.select_all.assert_called_once_with()
		request = self.client.start_describe_changes.call_args.args[0]
		self.assertEqual([item.name for item in request.items], ['a.txt'])

	def test_empty_folder_after_select_all_stops(self) -> None:
		self.pane.get_selected_files.return_value = []
		self.alert.return_value = YES
		self.command()
		self.pane.select_all.assert_called_once_with()
		self.assertIn('No files', self.alert.call_args.args[0])
		self.signed_in_client.assert_not_called()

	def test_empty_input_or_escape_stops(self) -> None:
		for value in (None, '', '  '):
			with self.subTest(value=value):
				self.input.return_value = value
				self.command()
				self.signed_in_client.assert_not_called()
		self.save_history.assert_not_called()

	def test_initial_prompt_filters_saved_descriptions(self) -> None:
		self.history.return_value = ['Prefix invoice names', 'Copy receipts']
		self.input.return_value = None
		self.command()
		completions = self.input.call_args.kwargs.get('get_completions')
		self.assertIsNotNone(completions)
		self.assertEqual(completions(''), ['Prefix invoice names', 'Copy receipts'])
		self.assertEqual(completions('NAME inv'), ['Prefix invoice names'])
		self.assertEqual(completions('invoice copy'), [])
		self.history.assert_called_once_with(
			'Core Settings.json', 'describe_changes_history', []
		)

	def test_incognito_offers_saved_descriptions_without_recording(self) -> None:
		self.history.return_value = ['Copy receipts']
		with patch('fman.impl.incognito._enabled', True):
			self.command()
		completions = self.input.call_args.kwargs.get('get_completions')
		self.assertIsNotNone(completions)
		self.assertEqual(completions(''), ['Copy receipts'])
		self.save_history.assert_not_called()
		self.client.start_describe_changes.assert_called_once()

	def test_request_sends_only_names_dates_sizes_and_user_text(self) -> None:
		name = 'café.txt'
		self.input.return_value = '  Rename the files  '
		(self.folder / 'folder').mkdir()
		self._select(name, 'folder', 'size-unavailable.txt')

		def query_metadata(url: str, field: str) -> int | datetime | None:
			if url.endswith('/folder') or url.endswith('/size-unavailable.txt'):
				raise OSError('metadata unavailable')
			if field == 'size_bytes':
				return 25
			return datetime(2026, 1, 15, 14, 30, 22, 234)

		self.query.side_effect = query_metadata
		self.command()
		title = self.input.call_args.args[0]
		self.assertIn('3 files', title)
		self.assertIn('names', title)
		self.assertIn('fman AI service', title)
		request = self.client.start_describe_changes.call_args.args[0]
		self.assertEqual(request.to_json(), {
			'message': 'Rename the files',
			'current_time': '2026-12-26 14:03:11',
			'folder_name': 'selected-folder',
			'other_folder_name': 'other-folder',
			'items': [
				{'name': name, 'is_directory': False, 'size_bytes': 25,
				 'modified_at': '2026-01-15 14:30:22'},
				{'name': 'folder', 'is_directory': True, 'size_bytes': None,
				 'modified_at': None},
				{'name': 'size-unavailable.txt', 'is_directory': False,
				 'size_bytes': None, 'modified_at': None},
			],
		})
		self.assertNotIn(
			call(as_url(self.folder / 'folder'), 'size_bytes'),
			self.query.call_args_list,
		)
		self.save_history.assert_called_once_with(
			'Core Settings.json', 'describe_changes_history', ['Rename the files']
		)

	def test_other_pane_without_local_folder_sends_no_name(self) -> None:
		self.other_pane.get_path.return_value = 'zip://archive.zip'
		self.command()
		request = self.client.start_describe_changes.call_args.args[0]
		self.assertIsNone(request.other_folder_name)

	def test_lost_sign_in_stops_before_starting_request(self) -> None:
		self.signed_in_client.return_value = None
		self.command()
		self.status.assert_called_once_with('Signed out of fman account')
		self.client.start_describe_changes.assert_not_called()

	def test_waiting_can_be_canceled_between_polls(self) -> None:
		self.client.get_described_changes.return_value = None

		def check_canceled(task: Task) -> None:
			if self.elapsed:
				raise Task.Canceled()

		with patch.object(Task, 'check_canceled', check_canceled):
			self.command()
		self.client.get_described_changes.assert_called_once_with(19)
		self.preview.assert_not_called()
		self.runner.assert_not_called()
		self.status.assert_not_called()

	def test_pending_result_times_out_at_120_seconds(self) -> None:
		self.client.get_described_changes.return_value = None
		self.command()
		self.assertEqual(self.submit.call_args.args[0].get_title(), 'Asking the AI')
		self.assertEqual(self.elapsed, 120)
		self.assertEqual(self.sleep.call_args_list, [call(2)] * 60)
		self.assertEqual(self.client.get_described_changes.call_count, 60)
		self.status.assert_called_once_with(
			'Could not describe changes: The AI service did not answer in time.'
		)
		self.preview.assert_not_called()

	def test_result_arriving_after_the_deadline_is_ignored(self) -> None:
		def slow_poll(request_id: int) -> DescribedChanges:
			self._advance_time(121)
			return DescribedChanges((self._rename('a.txt', 'late.txt'),), None)

		self.client.get_described_changes.side_effect = slow_poll
		self.command()
		self.status.assert_called_once_with(
			'Could not describe changes: The AI service did not answer in time.'
		)
		self.preview.assert_not_called()
		self.runner.assert_not_called()

	def test_refine_polls_again_for_same_request_and_updates_preview(self) -> None:
		first = self._rename('a.txt', 'today.txt')
		second = self._rename('a.txt', 'today_a.txt')
		self.client.get_described_changes.side_effect = [
			None, DescribedChanges((first,), None),
			None, DescribedChanges((second,), 'Updated'),
		]
		self.preview.side_effect = [RefineDescribedChanges('Use an underscore'), None]
		self.command()
		self.client.start_describe_changes.assert_called_once()
		self.client.refine_described_changes.assert_called_once_with(
			19, 'Use an underscore'
		)
		self.assertEqual(
			self.client.get_described_changes.call_args_list, [call(19)] * 4
		)
		self.assertEqual(self.sleep.call_args_list, [call(2), call(2)])
		for shown, operation in zip(self.preview.call_args_list, (first, second)):
			self.assertEqual(shown.args[0].steps[0].operation, operation)
		self.assertEqual(self.preview.call_args.args[1], 'Updated')
		self.runner.assert_not_called()
		self.save_history.assert_called_once_with(
			'Core Settings.json', 'describe_changes_history', ['Rename the files']
		)

	def test_expired_token_while_polling_clears_token(self) -> None:
		self.client.get_described_changes.side_effect = FmanApiAuthError('expired')
		self.command()
		self.clear_token.assert_called_once_with()
		self.status.assert_called_once_with('Signed out of fman account')
		self.preview.assert_not_called()

	def test_api_error_while_starting_is_reported(self) -> None:
		def refuse_request(request: DescribeChangesRequest) -> None:
			self.save_history.assert_called_once_with(
				'Core Settings.json', 'describe_changes_history', ['Rename the files']
			)
			raise FmanApiError('Please try again')

		self.client.start_describe_changes.side_effect = refuse_request
		self.command()
		self.status.assert_called_once_with(
			'Could not describe changes: Please try again'
		)
		self.clear_token.assert_not_called()
		self.submit.assert_not_called()

	def test_error_message_from_api_is_displayed_as_text(self) -> None:
		self.client.start_describe_changes.side_effect = FmanApiError(
			'<a href="https://example.invalid">Some text</a>'
		)
		self.command()
		message = self.status.call_args.args[0]
		self.assertNotIn('<a ', message)
		self.assertIn('&lt;a ', message)

	def test_only_revalidated_ticked_changes_run_and_alert_lists_remaining_work(
		self
	) -> None:
		self._select('a.txt', 'b.txt', 'c.txt', 'd.txt')
		blocked = self._rename('a.txt', 'b.txt')
		unchecked = self._rename('b.txt', 'free.txt')
		first = self._rename('c.txt', 'other.txt')
		second = self._rename('d.txt', 'later.txt')
		self.client.get_described_changes.return_value = DescribedChanges(
			(blocked, unchecked, first, second), None
		)

		def tick_changes(plan, message):
			self.assertEqual(len(plan.steps), 4)
			return ApplyDescribedChanges((plan.steps[0], *plan.steps[2:]))

		def apply_changes(pane, plan):
			self.assertIs(pane, self.pane)
			self.assertEqual([step.operation for step in plan.steps], [first, second])
			return ApplyChangesResult(
				failed_step=plan.steps[0], error=OSError('access denied'),
				unrun_steps=(plan.steps[1],), temporary_urls=('fman-rename-tmp',),
				rollback_failures=('Could not restore a moved item',),
			)

		self.preview.side_effect = tick_changes
		self.runner.side_effect = apply_changes
		self.command()
		self.runner.assert_called_once()
		self.alert.assert_called_once()
		message = self.alert.call_args.args[0]
		for part in (
			'a.txt', 'b.txt', 'already exists', 'c.txt', 'other.txt', 'access denied',
			'd.txt', 'later.txt', 'Undo restores', 'Could not restore a moved item',
		):
			self.assertIn(part, message)
		self.assertNotIn('free.txt', message)

	def _select(self, *names: str) -> None:
		for name in names:
			path = self.folder / name
			if not path.exists():
				path.touch()
		self.pane.get_selected_files.return_value = [
			as_url(self.folder / name) for name in names
		]

	def _patch(self, name: str, **kwargs) -> Mock:
		return self.enterContext(patch.object(commands, name, **kwargs))

	def _advance_time(self, seconds: float) -> None:
		self.elapsed += seconds

	@staticmethod
	def _rename(source: str, target: str) -> ChangeOperation:
		return ChangeOperation(ChangeOperationType.RENAME, source, target, False)
