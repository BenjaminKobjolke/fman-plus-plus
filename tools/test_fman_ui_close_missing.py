"""Exercise idempotent driver cleanup with isolated session directories."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from textwrap import dedent
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from cleanup_stages import CleanupResult, CleanupStage, CleanupStageError
from close_session_case import SESSION_ID, CloseSessionCase, recycled
import launch_setup
import session_cleanup
import session_folder
import session_reaper


class CloseMissingSessionTest(CloseSessionCase):
	def test_remove_session_folder_accepts_missing_root_and_second_removal(self):
		self.assertIsNone(session_reaper.remove_session_folder(self.target))
		self._write_session()
		self.assertIsNone(session_reaper.remove_session_folder(self.target))
		self.assertIsNone(session_reaper.remove_session_folder(self.target))
		self.assertFalse(self.target.exists())

	def test_close_session_skips_cleanup_for_an_already_removed_root(self):
		self.recycle.return_value = recycled(3)
		self.assertEqual(0, session_reaper.close_session(self.target))
		self.recycle.assert_not_called()
		self.kill.assert_not_called()

	def test_close_session_accepts_root_disappearing_before_metadata_read(self):
		self._write_session()
		self.recycle.return_value = recycled(2)
		read_metadata = session_cleanup._read_session_metadata

		def remove_before_read(path):
			shutil.rmtree(self.target)
			return read_metadata(path)

		with patch.object(session_cleanup, '_read_session_metadata',
				side_effect=remove_before_read):
			self.assertEqual(2, session_reaper.close_session(self.target))
		self.kill.assert_not_called()

	def test_close_session_reports_metadata_disappearing_from_surviving_root(self):
		self._write_session()
		read_metadata = session_cleanup._read_session_metadata

		def remove_before_read(path):
			path.unlink()
			return read_metadata(path)

		with patch.object(session_cleanup, '_read_session_metadata',
				side_effect=remove_before_read), self.assertRaises(FileNotFoundError):
			session_reaper.close_session(self.target)
		self.assertTrue(self.target.is_dir())
		self.recycle.assert_not_called()

	def test_close_completes_when_root_disappears_during_removal(self):
		self._write_session()
		self._write_current()
		self.recycle.return_value = recycled(4)
		rmtree = shutil.rmtree

		def competing_removal(path, *, onexc):
			rmtree(path)
			rmtree(path, onexc=onexc)

		def remove(root):
			with patch.object(shutil, 'rmtree', side_effect=competing_removal):
				session_folder.remove_session_folder(root)
			return CleanupResult(CleanupStage.SESSION_DIRECTORY, 0)

		self.stages.remove_session_directory.side_effect = remove
		status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(0, status, output)
		self.assertEqual(4, output['recycle_bin_entries_removed'])
		self.kill.assert_called_once_with(123, 4.5)
		self.assertFalse(self.target.exists())
		self.assertFalse(self.current.exists())

	def test_remove_session_folder_reports_missing_child_if_root_survives(self):
		self.target.mkdir(parents=True)
		with patch.object(shutil, 'rmtree', side_effect=FileNotFoundError('child')), \
				self.assertRaisesRegex(FileNotFoundError, 'child'):
			session_reaper.remove_session_folder(self.target)
		self.assertTrue(self.target.is_dir())

	def test_close_absent_id_clears_its_matching_stale_pointer(self):
		self._write_current()
		self.recycle.return_value = recycled(2)
		self._assert_already_removed(*self._cli('close', '--session', SESSION_ID),
			removed=2)
		self.recycle.assert_called_once_with(self.target)
		self.kill.assert_not_called()
		self.unmap.assert_not_called()
		self.stop_phone.assert_not_called()
		self.assertFalse(self.current.exists())
		self.assertFalse(self.target.exists())

	def test_close_absent_id_without_current_does_not_create_directories(self):
		for parent_exists in (False, True):
			with self.subTest(parent_exists=parent_exists):
				if parent_exists:
					self.root.mkdir()
				self._assert_already_removed(
					*self._cli('close', '--session', SESSION_ID))
				self.assertEqual(parent_exists, self.root.exists())
				self.assertFalse(self.current.exists())
				self.assertFalse(self.target.exists())

	def test_named_close_can_be_repeated(self):
		self._write_session()
		self._write_current()
		self.recycle.side_effect = (recycled(2), recycled(0))
		self.assertEqual((0, {'ok': True, 'recycle_bin_entries_removed': 2}),
			self._cli('close', '--session', SESSION_ID))
		self._assert_already_removed(*self._cli('close', '--session', SESSION_ID))
		self.kill.assert_called_once_with(123, 4.5)

	def test_driver_process_exits_successfully_for_absent_id(self):
		# Isolating TEMP does not isolate the Windows Recycle Bin on its volume.
		run_driver = dedent('''
			from pathlib import Path
			import sys

			driver = sys.argv.pop(1)
			sys.path.insert(0, str(Path(driver).parents[1]))
			from test_fman_ui_cleanup_stages import without_real_recycle_bin
			import fman_ui
			with without_real_recycle_bin():
			    sys.exit(fman_ui.main())
		''')
		result = subprocess.run([
			sys.executable, '-c', run_driver, fman_ui.__file__, 'close', '--session',
			SESSION_ID,
		], capture_output=True, text=True, timeout=15, check=False)
		self.assertEqual(0, result.returncode, result.stdout + result.stderr)
		self._assert_already_removed(result.returncode, json.loads(result.stdout))
		self.assertFalse(self.root.exists())

	def test_named_close_still_rejects_invalid_id_and_missing_or_bad_metadata(self):
		status, output = self._cli('close', '--session', '../' + SESSION_ID)
		self.assertEqual(1, status)
		self.assertIn('Invalid session id', output['error'])
		self.target.mkdir(parents=True)
		status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(1, status)
		self.assertIn('closed or reaped', output['error'])
		for content in ('{', 'null', '{}'):
			with self.subTest(content=content):
				self.metadata.write_text(content, encoding='utf-8')
				status, output = self._cli('close', '--session', SESSION_ID)
				self.assertEqual(1, status)
				self.assertIn('error', output)
				self.assertEqual(content, self.metadata.read_text(encoding='utf-8'))
		self.recycle.assert_not_called()

	def test_named_state_still_errors_when_target_is_absent(self):
		status, output = self._cli('state', '--session', SESSION_ID)
		self.assertEqual(1, status)
		self.assertIn('closed or reaped', output['error'])
		self.recycle.assert_not_called()

	def test_close_reports_root_access_error_during_missing_root_check(self):
		lstat = Path.lstat

		def inaccessible_target(path):
			if path == self.target:
				raise PermissionError('cannot inspect target')
			return lstat(path)

		with patch.object(Path, 'lstat', autospec=True,
				side_effect=inaccessible_target):
			status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(1, status)
		self.assertIn('cannot inspect target', output['error'])
		self.recycle.assert_not_called()

	def test_close_keeps_failures_visible_even_when_root_is_missing(self):
		self._write_current()
		self.stages.remove_session_directory.side_effect = CleanupStageError(
			CleanupResult(CleanupStage.SESSION_DIRECTORY, 0.1), 'failed')
		status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(1, status)
		self.assertEqual(CleanupStage.SESSION_DIRECTORY, output['cleanup_stage'])
		self.assertTrue(self.current.exists())
		stored = json.loads(self.metadata.read_text(encoding='utf-8'))
		self.assertEqual(SESSION_ID, stored['session_id'])
		self.assertNotIn('pid', stored)
		self.assertEqual(output['error'], stored['cleanup_error'])
		self.kill.assert_not_called()

	def test_close_preserves_diagnostics_after_process_phone_or_removal_failure(self):
		self._write_session(virtual_phone={'session_id': SESSION_ID})
		self._write_current()
		private_detail = 'private fixture contents'
		remove_error = CleanupStageError(
			CleanupResult(CleanupStage.SESSION_DIRECTORY, 0.1), 'failed')
		for operation, error, stage in (
			(self.kill, RuntimeError(private_detail), CleanupStage.FMAN_PROCESS),
			(self.stop_phone, RuntimeError(private_detail), CleanupStage.VIRTUAL_PHONE),
			(self.stages.remove_session_directory, remove_error,
				CleanupStage.SESSION_DIRECTORY),
		):
			with self.subTest(stage=stage):
				operation.side_effect = error
				status, output = self._cli('close', '--session', SESSION_ID)
				operation.side_effect = None
				self.assertEqual(1, status, output)
				self.assertEqual(stage, output['cleanup_stage'])
				stored = json.loads(self.metadata.read_text(encoding='utf-8'))
				self.assertEqual(output['error'], stored['cleanup_error'])
				self.assertNotIn(private_detail, json.dumps(stored))
				self.assertTrue(self.current.exists())

	def test_failed_launch_cleanup_accepts_an_already_removed_root(self):
		with patch.object(launch_setup, 'unmap_session_drive', autospec=True):
			self.assertIsNone(launch_setup.cleanup_failed_launch({}, self.target))
		self.assertFalse(self.root.exists())
