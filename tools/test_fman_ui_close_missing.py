"""Exercise idempotent driver cleanup with isolated session directories."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
import launch_setup
import session_reaper
import session_select

SESSION_ID = 'a' * 32
OTHER_ID = 'b' * 32
ALREADY_REMOVED = 'Session directory already removed; cleanup complete.'


class CloseMissingSessionTest(TestCase):
	def setUp(self) -> None:
		self.temp = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.root = self.temp / 'fman-ui'
		self.target = self.root / SESSION_ID
		self.metadata = self.target / session_reaper.SESSION_FILE
		self.current = self.root / session_select.CURRENT_FILE
		self.enterContext(patch.dict(os.environ, {'TEMP': str(self.temp)}))
		self.recycle = self.enterContext(patch.object(
			session_reaper, 'cleanup_session', autospec=True, return_value=0))
		self.kill = self.enterContext(patch.object(
			session_reaper, 'kill_process', autospec=True))
		self.unmap = self.enterContext(patch.object(
			session_reaper, 'unmap_session_drive', autospec=True))
		self.stop_phone = self.enterContext(patch.object(
			session_reaper, 'stop_virtual_phone', autospec=True))

	def _data(self, session_id: str, **fields) -> dict:
		return {'session_id': session_id,
			'profile': str(self.root / session_id / 'profile'),
			'pid': 123, 'start_time': 4.5, **fields}

	def _write_session(self, session_id: str = SESSION_ID, **fields) -> Path:
		root = self.root / session_id
		root.mkdir(parents=True)
		(root / session_reaper.SESSION_FILE).write_text(
			json.dumps(self._data(session_id, **fields)), encoding='utf-8')
		return root

	def _write_current(self, session_id: str = SESSION_ID, **fields) -> None:
		session_reaper.write_json_atomic(self.current, self._data(session_id, **fields))

	def _cli(self, *args: str) -> tuple[int, dict]:
		output = StringIO()
		with redirect_stdout(output):
			status = fman_ui.main(list(args))
		return status, json.loads(output.getvalue())

	def _assert_already_removed(self, status: int, output: dict,
			removed: int = 0) -> None:
		self.assertEqual(0, status, output)
		self.assertEqual({'ok': True, 'recycle_bin_entries_removed': removed,
			'message': ALREADY_REMOVED}, output)

	def test_remove_session_folder_accepts_missing_root_and_second_removal(self):
		self.assertIsNone(session_reaper.remove_session_folder(self.target))
		self._write_session()
		self.assertIsNone(session_reaper.remove_session_folder(self.target))
		self.assertIsNone(session_reaper.remove_session_folder(self.target))
		self.assertFalse(self.target.exists())

	def test_close_session_keeps_recycle_count_for_absent_root(self):
		self.recycle.return_value = 3
		self.assertEqual(3, session_reaper.close_session(self.target))
		self.recycle.assert_called_once_with(self.target)
		self.kill.assert_not_called()

	def test_close_session_accepts_root_disappearing_before_metadata_read(self):
		self._write_session()
		self.recycle.return_value = 2
		read_metadata = session_reaper._read_session_metadata

		def remove_before_read(path):
			shutil.rmtree(self.target)
			return read_metadata(path)

		with patch.object(session_reaper, '_read_session_metadata',
				side_effect=remove_before_read):
			self.assertEqual(2, session_reaper.close_session(self.target))
		self.kill.assert_not_called()

	def test_close_session_reports_metadata_disappearing_from_surviving_root(self):
		self._write_session()
		read_metadata = session_reaper._read_session_metadata

		def remove_before_read(path):
			path.unlink()
			return read_metadata(path)

		with patch.object(session_reaper, '_read_session_metadata',
				side_effect=remove_before_read), self.assertRaises(FileNotFoundError):
			session_reaper.close_session(self.target)
		self.assertTrue(self.target.is_dir())
		self.recycle.assert_not_called()

	def test_close_completes_when_root_disappears_during_removal(self):
		self._write_session()
		self._write_current()
		self.recycle.return_value = 4
		rmtree = shutil.rmtree

		def competing_removal(path, *, onexc):
			rmtree(path)
			rmtree(path, onexc=onexc)

		with patch.object(shutil, 'rmtree', side_effect=competing_removal):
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
		self.recycle.return_value = 2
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
		self.recycle.side_effect = (2, 0)
		self.assertEqual((0, {'ok': True, 'recycle_bin_entries_removed': 2}),
			self._cli('close', '--session', SESSION_ID))
		self._assert_already_removed(*self._cli('close', '--session', SESSION_ID))
		self.kill.assert_called_once_with(123, 4.5)

	def test_driver_process_exits_successfully_for_absent_id(self):
		# Isolating TEMP does not isolate the Windows Recycle Bin on its volume.
		run_driver = dedent('''
			from pathlib import Path
			import runpy
			import sys
			from unittest.mock import patch

			driver = sys.argv.pop(1)
			sys.path.insert(0, str(Path(driver).parent))
			with patch('recycle_cleanup._is_windows', return_value=False):
			    runpy.run_path(driver, run_name='__main__')
		''')
		result = subprocess.run([
			sys.executable, '-c', run_driver, fman_ui.__file__, 'close', '--session',
			SESSION_ID,
		], capture_output=True, text=True, timeout=15, check=False)
		self.assertEqual(0, result.returncode, result.stdout + result.stderr)
		self._assert_already_removed(result.returncode, json.loads(result.stdout))
		self.assertFalse(self.root.exists())

	def test_close_absent_id_preserves_other_session_and_current(self):
		other = self._write_session(OTHER_ID)
		self._write_current(OTHER_ID)
		sentinel = other / 'fixture.txt'
		sentinel.write_bytes(b'other session fixture')
		paths = (other / session_reaper.SESSION_FILE, sentinel, self.current)
		before = [path.read_bytes() for path in paths]
		self._assert_already_removed(*self._cli('close', '--session', SESSION_ID))
		self.assertEqual(before, [path.read_bytes() for path in paths])
		self.kill.assert_not_called()

	def test_unqualified_close_stops_resources_owned_by_stale_current(self):
		self._write_current(virtual_phone={'session_id': SESSION_ID})
		self._assert_already_removed(*self._cli('close'))
		self.kill.assert_called_once_with(123, 4.5)
		self.stop_phone.assert_called_once_with({'session_id': SESSION_ID})
		self.unmap.assert_called_once()
		self.assertFalse(self.current.exists() or self.target.exists())

	def test_unqualified_close_keeps_stale_ownership_when_stopping_fails(self):
		self._write_current()
		self.kill.side_effect = RuntimeError('stop process failed')
		self.assertEqual((1, {'error': 'stop process failed'}), self._cli('close'))
		stored = json.loads(self.metadata.read_text(encoding='utf-8'))
		self.assertEqual((123, 4.5), (stored['pid'], stored['start_time']))
		self.assertTrue(self.current.exists())

	def test_unqualified_close_still_requires_an_unambiguous_current(self):
		status, output = self._cli('close')
		self.assertEqual(1, status)
		self.assertIn(session_select.CURRENT_FILE, output['error'])
		self._write_session()
		self._write_session(OTHER_ID)
		self._write_current()
		with patch.object(session_select, 'is_stale', return_value=False):
			status, output = self._cli('close')
		self.assertEqual(1, status)
		self.assertIn('Several fman UI sessions', output['error'])
		self.recycle.assert_not_called()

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
		with patch.object(shutil, 'rmtree', side_effect=PermissionError('denied')):
			status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(1, status)
		self.assertIn('Could not remove fman session directory', output['error'])
		self.assertIn('denied', output['error'])
		self.assertTrue(self.current.exists())

	def test_close_preserves_diagnostics_after_process_phone_or_removal_failure(self):
		self._write_session(virtual_phone={'session_id': SESSION_ID})
		self._write_current()
		with patch.object(shutil, 'rmtree') as remove:
			for operation, error, key in (
				(self.kill, RuntimeError('stop process failed'), 'cleanup_error'),
				(self.stop_phone, RuntimeError('detach failed'),
					'virtual_phone_cleanup_error'),
				(remove, PermissionError('still denied'), 'cleanup_error'),
			):
				with self.subTest(error=error):
					operation.side_effect = error
					status, output = self._cli('close', '--session', SESSION_ID)
					operation.side_effect = None
					self.assertEqual(1, status)
					self.assertIn(str(error), output['error'])
					stored = json.loads(self.metadata.read_text(encoding='utf-8'))
					self.assertEqual(str(error), stored[key])
					self.assertTrue(self.current.exists())

	def test_failed_launch_cleanup_accepts_an_already_removed_root(self):
		with patch.object(launch_setup, 'unmap_session_drive', autospec=True):
			self.assertIsNone(launch_setup.cleanup_failed_launch({}, self.target))
		self.assertFalse(self.root.exists())
