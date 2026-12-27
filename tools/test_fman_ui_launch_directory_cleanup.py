"""Check launch and named close after a stale session directory worker fails."""

from collections.abc import Callable
from errno import EACCES
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from test_fman_ui_launch_cleanup_integration import _invoke_driver
from cleanup_stages import CleanupResult, CleanupStage, CleanupStageError, CleanupStages
from cleanup_stages import _WorkerProgress
import fman_ui
import session_cleanup_diagnostics
import session_reaper
from session_select import CURRENT_FILE, SESSION_FILE


class LaunchDirectoryCleanupTest(TestCase):
	"""Pin the launch policy and JSON diagnostics for directory worker failures."""
	def setUp(self) -> None:
		self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.old = self.root / ('a' * 32)
		self.old.mkdir()
		self.metadata = self.old / SESSION_FILE
		self.current = self.root / CURRENT_FILE
		self.original = {'session_id': self.old.name,
			'profile': str(self.old / 'profile'), 'pid': 0, 'start_time': 1.25,
			'fman_pid': 0, 'fman_start_time': 1.5,
			'sync_fixture': {'run_id': 'original-fixture'}}
		for path in (self.metadata, self.current):
			session_reaper.write_json_atomic(path, self.original)
		self.enterContext(patch.object(fman_ui, '_root', return_value=self.root))
		self.start = self.enterContext(patch.object(fman_ui, '_start_fman'))
		self.enterContext(patch.object(fman_ui, 'detached_popen'))
		self.enterContext(patch.object(fman_ui, 'describe_build', autospec=True,
			return_value=Mock(to_dict=lambda: {})))
		self.enterContext(patch.object(session_reaper, 'is_stale', return_value=True))
		self.enterContext(patch.object(session_reaper, 'kill_process', autospec=True))
		recycled = CleanupResult(CleanupStage.RECYCLE_BIN, 0.1, 3)
		self.enterContext(patch.object(CleanupStages, 'clean_recycle_bin',
			autospec=True, return_value=recycled))
		self.remove = self.enterContext(patch.object(CleanupStages,
			'remove_session_directory', autospec=True))

	def test_sharing_and_lock_violations_preserve_retry_and_start_new_session(self):
		for code in (32, 33):
			with self.subTest(code=code):
				self.remove.side_effect = self._remove_then_fail(code)
				status, launch = self._command('launch')
				self.assertEqual(0, status, launch)
				self.start.assert_called_once()
				self.start.reset_mock()
				new_id = launch['session_id']
				self.assertNotEqual(self.old.name, new_id)
				self.assertEqual(new_id, self._read(self.current)['session_id'])
				warning, = launch['cleanup_warnings']
				self.assertEqual(self.old.name, warning['session_id'])
				self._assert_directory_diagnostic(warning)
				self._assert_retry_command(warning)
				self.assertEqual(code, warning['cleanup_winerror'])
				self.assertIn(f'WinError {code}', warning['message'])
				self.assertNotIn(str(self.root), json.dumps(warning))
				self._assert_retry_record(code)
				session_reaper.remove_session_folder(self.root / new_id)

	def test_named_close_stays_nonzero_and_preserves_retry(self):
		self.remove.side_effect = self._remove_then_fail(32)
		status, closed = self._command('close', '--session', self.old.name)
		self.assertEqual(1, status, closed)
		self.assertIn('WinError 32', closed['error'])
		self.assertEqual(32, closed['cleanup_winerror'])
		self.assertNotIn('cleanup_warnings', closed)
		self._assert_directory_diagnostic(closed)
		self._assert_retry_record(32)
		self.assertEqual(self.original, self._read(self.current))

	def test_readiness_failure_keeps_directory_warning(self):
		self.remove.side_effect = self._remove_then_fail(32)
		self.start.side_effect = RuntimeError('readiness failed')
		status, failed = self._command('launch')
		self.assertEqual(1, status, failed)
		self.assertIn('readiness failed', failed['error'])
		self.assertNotIn('session_id', failed)
		warning, = failed['cleanup_warnings']
		self.assertEqual(self.old.name, warning['session_id'])
		self._assert_directory_diagnostic(warning)
		self.assertEqual(32, warning['cleanup_winerror'])
		self._assert_retry_record(32)

	def test_missing_unknown_or_access_denied_code_is_fatal(self):
		for code in (None, 5, 87):
			with self.subTest(code=code):
				failure = self._native_failure(code)
				if code is None:
					# Even convincing diagnostic text is insufficient evidence.
					failure.detail = 'failed (Permission denied, WinError 32)'
				self.remove.side_effect = failure
				failed = self._assert_fatal()
				if code is None:
					self.assertNotIn('cleanup_winerror', failed)
				else:
					self.assertEqual(code, failed['cleanup_winerror'])

	def test_crash_timeout_and_incomplete_worker_exit_are_fatal(self):
		for detail in ('worker crashed', 'timed out'):
			with self.subTest(detail=detail):
				self.remove.side_effect = CleanupStageError(
					self._directory_result(), detail, worker_stopped=True)
				self.assertIn(detail, self._assert_fatal()['error'])
		for stopped in (False, None):
			with self.subTest(worker_stopped=stopped):
				failure = self._native_failure(32)
				failure.worker_stopped = stopped
				self.remove.side_effect = failure
				self._assert_fatal()

	def test_failed_retry_metadata_write_is_fatal(self):
		self.remove.side_effect = self._native_failure(32)
		with patch.object(session_cleanup_diagnostics, 'write_json_atomic',
				side_effect=OSError('private path detail')):
			failed = self._assert_fatal()
		self.assertIn('could not save retry metadata', failed['error'])
		self.assertEqual(32, failed['cleanup_winerror'])
		self.assertEqual(self.original, self._read(self.metadata))

	def _assert_fatal(self) -> dict:
		with patch.object(fman_ui.uuid, 'uuid4') as allocate:
			status, failed = self._command('launch')
		self.assertEqual(1, status, failed)
		allocate.assert_not_called()
		self.start.assert_not_called()
		self.assertNotIn('session_id', failed)
		self.assertNotIn('cleanup_warnings', failed)
		self.assertEqual(self.old.name, failed['cleanup_session_id'])
		self._assert_directory_diagnostic(failed)
		self._assert_retry_command(failed)
		self.assertEqual(self.original, self._read(self.current))
		return failed

	def _assert_directory_diagnostic(self, response: dict) -> None:
		self.assertEqual(CleanupStage.SESSION_DIRECTORY, response['cleanup_stage'])
		self.assertEqual(2.28, response['cleanup_elapsed_seconds'])
		self.assertEqual(3, response['recycle_bin_entries_removed'])

	def _assert_retry_command(self, response: dict) -> None:
		self.assertTrue(response['retry_command'].endswith(
			f'close --session {self.old.name}'))

	def _assert_retry_record(self, code: int) -> None:
		retry = self._read(self.metadata)
		self.assertEqual(self.original, {key: retry[key] for key in self.original})
		self.assertIn(f'WinError {code}', retry['cleanup_error'])
		self.assertEqual(code, retry['cleanup_winerror'])
		self.assertEqual(3, retry['cleanup_recycle_bin_entries_removed'])

	def _remove_then_fail(self, code: int) -> Callable[[CleanupStages, Path], None]:
		def remove(_stages: CleanupStages, root: Path) -> None:
			if root == self.old:
				self.metadata.unlink()
				raise self._native_failure(code)
			session_reaper.remove_session_folder(root)
		return remove

	def _native_failure(self, code: int | None) -> CleanupStageError:
		error = PermissionError(EACCES, 'private worker detail', str(self.old))
		error.winerror = code
		progress = _WorkerProgress()
		progress.record_error(error)
		with self.assertRaises(CleanupStageError) as caught:
			progress.raise_failure(self._directory_result())
		return caught.exception

	@staticmethod
	def _directory_result() -> CleanupResult:
		return CleanupResult(CleanupStage.SESSION_DIRECTORY, 2.28)

	@staticmethod
	def _read(path: Path) -> dict:
		return json.loads(path.read_bytes())

	@staticmethod
	def _command(*args: str) -> tuple[int, dict]:
		result = _invoke_driver(*args)
		return result.returncode, json.loads(result.stdout)
