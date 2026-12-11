"""Tests for Robocopy progress and completion reporting."""

import os
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest import TestCase
from unittest.mock import Mock, patch

from fman.url import as_url
from fman.impl.transfer_summary import TransferSummary, TransferVerb

from robocopy_plugin.jobs import Job, Plan, Source
from robocopy_plugin.settings import Settings
from robocopy_plugin.transfer import Transfer


class TransferTest(TestCase):
	def _plan(self, move=False, settings=None):
		entry = Source(r'C:\src\file.txt', 'file.txt', False, (1, 2, 3))
		job = Job(r'C:\src', r'C:\dst', (entry,), ('file.txt',))
		return Plan(
			r'C:\src', r'C:\dst', (1, 2, 3), (job,), settings or Settings(), move
		)

	def _plan_for_paths(self, source, destination, entries, move=False):
		names = tuple(entry.name for entry in entries)
		job = Job(source, destination, tuple(entries), names)
		return Plan(
			source, destination, (1, 2, 3), (job,), Settings(), move
		)

	def _core_stub(self, helper):
		core = ModuleType('core')
		descript_ion = ModuleType('core.descript_ion')
		descript_ion.copy_comments = helper
		descript_ion.move_comments = helper
		core.descript_ion = descript_ion
		return {'core': core, 'core.descript_ion': descript_ion}

	def test_move_syncs_only_arrived_items_whose_sources_are_gone(self):
		with TemporaryDirectory() as root:
			source = os.path.join(root, 'source')
			destination = os.path.join(root, 'destination')
			os.makedirs(source)
			os.makedirs(destination)
			arrived = Source(
				os.path.join(source, 'arrived.txt'), 'arrived.txt', False, (1, 2, 3)
			)
			still_present = Source(
				os.path.join(source, 'still.txt'), 'still.txt', False, (1, 2, 3)
			)
			with open(os.path.join(destination, arrived.name), 'w'):
				pass
			with open(os.path.join(destination, still_present.name), 'w'):
				pass
			with open(still_present.path, 'w'):
				pass
			transfer = Transfer(
				'Move with robocopy',
				self._plan_for_paths(
					source, destination, (arrived, still_present), True
				),
				None, 'robocopy.exe'
			)
			move_comments = Mock()
			with patch.dict(sys.modules, self._core_stub(move_comments)):
				transfer._sync_comments()

		move_comments.assert_called_once_with([(
			as_url(arrived.path), as_url(os.path.join(destination, arrived.name))
		)])

	def test_copy_syncs_only_items_present_at_destination(self):
		with TemporaryDirectory() as root:
			source = os.path.join(root, 'source')
			destination = os.path.join(root, 'destination')
			os.makedirs(source)
			os.makedirs(destination)
			copied = Source(
				os.path.join(source, 'copied.txt'), 'copied.txt', False, (1, 2, 3)
			)
			missing = Source(
				os.path.join(source, 'missing.txt'), 'missing.txt', False, (1, 2, 3)
			)
			with open(copied.path, 'w'):
				pass
			with open(os.path.join(destination, copied.name), 'w'):
				pass
			transfer = Transfer(
				'Copy with robocopy',
				self._plan_for_paths(source, destination, (copied, missing)),
				None, 'robocopy.exe'
			)
			copy_comments = Mock()
			with patch.dict(sys.modules, self._core_stub(copy_comments)):
				transfer._sync_comments()

		copy_comments.assert_called_once_with([(
			as_url(copied.path), as_url(os.path.join(destination, copied.name))
		)])

	def test_comment_sync_error_is_shown_without_escaping(self):
		with TemporaryDirectory() as root:
			source = os.path.join(root, 'source')
			destination = os.path.join(root, 'destination')
			os.makedirs(source)
			os.makedirs(destination)
			entry = Source(
				os.path.join(source, 'file.txt'), 'file.txt', False, (1, 2, 3)
			)
			with open(os.path.join(destination, entry.name), 'w'):
				pass
			transfer = Transfer(
				'Copy with robocopy',
				self._plan_for_paths(source, destination, (entry,)),
				None, 'robocopy.exe'
			)
			copy_comments = Mock(side_effect=OSError('read only'))
			with patch.dict(sys.modules, self._core_stub(copy_comments)), \
					patch.object(transfer, 'show_alert') as show_alert:
				transfer._sync_comments()

		show_alert.assert_called_once_with(
			'Could not update file comments: read only'
		)

	@patch('robocopy_plugin.transfer.windows.run', return_value=(1, 'copied'))
	@patch('robocopy_plugin.transfer.planner.recheck')
	def test_updates_progress_and_reports_success(self, _recheck, _run):
		transfer = Transfer('Copy with robocopy', self._plan(), None, 'robocopy.exe')
		with patch.object(transfer, 'set_text') as set_text, \
				patch.object(transfer, 'set_progress') as set_progress, \
				patch.object(transfer, 'show_alert') as show_alert, \
				patch('robocopy_plugin.transfer.fman.show_status_message') as status:
			transfer()
		self.assertTrue(set_text.called)
		set_progress.assert_called_with(1)
		show_alert.assert_not_called()
		self.assertIn('Robocopy copy', status.call_args.args[0])
		self.assertIn('completed for 1 selected file', status.call_args.args[0])
		status.assert_called_once()

	def test_status_distinguishes_noop_mismatch_and_failure(self):
		transfer = Transfer('Copy with robocopy', self._plan(), None, 'robocopy.exe')
		transfer._summary = TransferSummary(TransferVerb.COPY, clock=lambda: 0.0)
		transfer._summary.add_selection('one', False)
		transfer._summary.freeze()
		transfer._result_codes = [0]
		self.assertEqual(
			'No files needed copying in 0.0 s',
			transfer._status_message(False, 0, 0),
		)
		transfer._result_codes = [5]
		self.assertIn('finished with mismatches', transfer._status_message(False, 0, 0))
		self.assertIn('stopped with errors', transfer._status_message(True, 0, 0))

	def test_status_qualifies_partial_move_and_never_claims_copied_total(self):
		plan = self._plan_for_paths(
			r'C:\src', r'C:\dst',
			(Source(r'C:\src\folder', 'folder', True, (1, 2, 3)),), True
		)
		transfer = Transfer('Move with robocopy', plan, None, 'robocopy.exe')
		transfer._summary = TransferSummary(TransferVerb.MOVE, clock=lambda: 0.0)
		transfer._summary.add_selection('folder', True)
		transfer._summary.freeze()
		transfer._result_codes = [1]
		self.assertIn('source items still present', transfer._status_message(False, 1, 0))
		self.assertIn('1 selected folder', transfer._status_message(False, 0, 0))
		transfer._result_codes = [0]
		self.assertEqual(
			'No files needed moving in 0.0 s', transfer._status_message(False, 0, 0)
		)

	@patch('robocopy_plugin.transfer.windows.run', return_value=(1, 'copied'))
	@patch('robocopy_plugin.transfer.planner.recheck')
	def test_opens_log_after_finishing_it(self, _recheck, _run):
		settings = Settings(log_enabled=True, open_log_on_finish=True)
		transfer = Transfer(
			'Copy with robocopy', self._plan(settings=settings), 'transfer.log',
			'robocopy.exe'
		)
		events = []
		with patch('robocopy_plugin.transfer.logs.TransferLog') as log_class, \
				patch('robocopy_plugin.transfer.os.startfile') as startfile, \
				patch('robocopy_plugin.transfer.fman.show_status_message'):
			log_class.return_value.finish.side_effect = lambda _summary: events.append(
				'finish'
			)
			startfile.side_effect = lambda _path: events.append('open')
			transfer()

		self.assertEqual(events, ['finish', 'open'])

	@patch('robocopy_plugin.transfer.windows.run', return_value=(16, 'failure details'))
	@patch('robocopy_plugin.transfer.planner.recheck')
	def test_reports_failure_output(self, _recheck, _run):
		transfer = Transfer(
			'Move with robocopy', self._plan(True), None, 'robocopy.exe'
		)
		with patch.object(transfer, 'show_alert') as show_alert, \
				patch('robocopy_plugin.transfer.fman.show_status_message'):
			transfer()
		self.assertIn('failure details', show_alert.call_args.args[0])

	@patch('robocopy_plugin.transfer.windows.run', return_value=(1, ''))
	@patch('robocopy_plugin.transfer.planner.recheck')
	def test_cancel_kills_operation_and_keeps_partial_change_message(
			self, _recheck, run
	):
		transfer = Transfer('Copy with robocopy', self._plan(), None, 'robocopy.exe')
		def cancel_during_process(*_args, check, **_kwargs):
			check()
			check()
			return 1, ''
		run.side_effect = cancel_during_process
		transfer.check_canceled = Mock(side_effect=[None, transfer.Canceled()])
		with patch.object(transfer, 'show_alert') as show_alert:
			transfer()
		show_alert.assert_called_once()
		self.assertIn('partial', show_alert.call_args.args[0].lower())
