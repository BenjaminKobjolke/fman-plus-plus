"""Check launch decisions and JSON with controlled cleanup-stage outcomes."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from test_fman_ui_cleanup_stages import CleanupStage, CleanupStageError, CleanupStages
from cleanup_stages import CleanupResult
import fman_ui
import session_cleanup_diagnostics
import session_reaper
from session_select import CURRENT_FILE


class LaunchCleanupTest(TestCase):
	def setUp(self) -> None:
		self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.current = self.root / CURRENT_FILE
		self.enterContext(patch.object(fman_ui, '_root', return_value=self.root))
		self.start = self.enterContext(patch.object(fman_ui, '_start_fman'))
		self.enterContext(patch.object(fman_ui, 'detached_popen'))
		self.enterContext(patch.object(fman_ui, 'describe_build', autospec=True,
			return_value=Mock(to_dict=lambda: {})))
		self.recycle = self.enterContext(patch.object(CleanupStages,
			'clean_recycle_bin', autospec=True, return_value=self._result(0.1)))
		self.remove = self.enterContext(patch.object(CleanupStages,
			'remove_session_directory', autospec=True,
			side_effect=lambda _stages, root: session_reaper.remove_session_folder(
				root)))

	def test_stalled_worker_preserves_retry_and_launches_a_fresh_session(self) -> None:
		old = self._stale('a')
		self.recycle.side_effect = self._recycle_failure(1.25, removed=2)
		status, output = self._launch()
		self.assertEqual(0, status, output)
		self.assertNotIn('error', output)
		self.assertNotEqual(old.name, output['session_id'])
		self.assertEqual(output['session_id'], self._read(self.current)['session_id'])
		self.start.assert_called_once()
		self.remove.assert_not_called()
		warning, = output['cleanup_warnings']
		self._assert_diagnostic(warning, old, CleanupStage.RECYCLE_BIN, 2)
		self.assertEqual(1.25, warning['cleanup_elapsed_seconds'])
		self.assertIn('timed out', warning['message'])
		self.assertNotIn(str(self.root), json.dumps(warning))
		retry = self._read(old / session_reaper.SESSION_FILE)
		self.assertEqual(2, retry['cleanup_recycle_bin_entries_removed'])
		self.assertTrue((old / 'keep').is_file())

	def test_empty_and_successfully_reaped_roots_have_no_warnings(self) -> None:
		for character in (None, 'a'):
			with self.subTest(stale=character):
				old = self._stale(character) if character else None
				status, output = self._launch()
				self.assertEqual(0, status, output)
				self.assertNotIn('cleanup_warnings', output)
				if old:
					self.assertFalse(old.exists())
				session_reaper.remove_session_folder(self.root / output['session_id'])
				self.current.unlink()

	def test_stale_sessions_share_the_allowance(self) -> None:
		stale = [self._stale(c) for c in 'abc']
		limits = []

		def slow_cleanup(stages, root):
			limits.append(stages._limits.recycle_bin_seconds)
			if len(limits) == 1:
				return self._result(2)
			raise self._recycle_failure(3.1)

		self.recycle.side_effect = slow_cleanup
		status, output = self._launch()
		self.assertEqual(0, status, output)
		self.assertEqual([5, 3], limits)
		failed, deferred = output['cleanup_warnings']
		self.assertIn('timed out', failed['message'])
		self.assertIn('allowance', deferred['message'])
		self.assertEqual(0, deferred['cleanup_elapsed_seconds'])
		removed, = [root for root in stale if not root.exists()]
		self.assertNotIn(removed.name, (failed['session_id'], deferred['session_id']))
		deferred_root = self.root / deferred['session_id']
		deferred_metadata = deferred_root / session_reaper.SESSION_FILE
		self.assertNotIn('cleanup_error', self._read(deferred_metadata))

	def test_later_launch_retries_a_preserved_crash_record(self) -> None:
		old = self._stale('a')
		self.recycle.side_effect = CleanupStageError(self._result(1, 1),
			'worker crashed (exit code 17)', worker_stopped=True)
		status, first = self._launch()
		self.assertEqual(0, status, first)
		warning, = first['cleanup_warnings']
		self.assertIn('worker crashed', warning['message'])
		self.assertTrue(old.exists())
		# Keep the already launched session out of the stale sweep.
		with patch.object(session_reaper, 'is_stale',
				side_effect=lambda root, now: root == old):
			self.recycle.side_effect = None
			status, later = self._launch()
		self.assertEqual(0, status, later)
		self.assertNotIn('cleanup_warnings', later)
		self.assertFalse(old.exists())

	def test_launch_readiness_failure_includes_earlier_cleanup_warning(self) -> None:
		old = self._stale('a')
		self.recycle.side_effect = self._recycle_failure(1)
		self.start.side_effect = RuntimeError('readiness failed')
		status, output = self._launch()
		self.assertEqual(1, status, output)
		self.assertEqual('readiness failed', output['error'])
		warning, = output['cleanup_warnings']
		self._assert_diagnostic(warning, old, CleanupStage.RECYCLE_BIN, 0)
		self.assertTrue(old.exists())

	def test_worker_that_cannot_be_stopped_is_fatal(self) -> None:
		old = self._stale('a')
		self.recycle.side_effect = CleanupStageError(self._result(6, 1),
			'timed out and could not stop its worker', worker_stopped=False)
		output = self._assert_fatal(old, CleanupStage.RECYCLE_BIN, 1)
		self.assertIn('could not stop', output['error'])
		self.assertIn('worker', output['recovery'])

	def test_retry_write_failure_is_fatal(self) -> None:
		old = self._stale('a')
		before = (old / session_reaper.SESSION_FILE).read_bytes()
		self.recycle.side_effect = self._recycle_failure(1, removed=2)
		with patch.object(session_cleanup_diagnostics, 'write_json_atomic',
				side_effect=OSError('private output: ' + str(old))):
			output = self._assert_fatal(old, CleanupStage.RECYCLE_BIN, 2)
		self.assertIn('could not save retry metadata', output['error'])
		self.assertEqual(before, (old / session_reaper.SESSION_FILE).read_bytes())

	def test_phone_ownership_mismatch_stops_launch_before_cleanup(self) -> None:
		old = self._stale('a', virtual_phone={'session_id': 'b' * 32})
		with patch.object(session_reaper, 'stop_virtual_phone') as stop:
			output = self._assert_fatal(old, CleanupStage.VIRTUAL_PHONE, 0)
		self.assertIn('ownership', output['error'])
		stop.assert_not_called()
		self.recycle.assert_not_called()

	def test_metadata_pointing_outside_the_session_is_fatal(self) -> None:
		old = self._stale('a', profile=str(self.root / 'external' / 'profile'))
		self._assert_fatal(old, 'session metadata validation', 0)
		self.recycle.assert_not_called()

	def test_mapped_drive_pointing_outside_the_session_is_fatal(self) -> None:
		old = self._stale('a', mapped_drive={'letter': 'Z:', 'path': str(self.root)})
		with patch.object(session_reaper, 'unmap_session_drive') as unmap:
			self._assert_fatal(old, CleanupStage.DRIVE_UNMAP, 0)
		unmap.assert_not_called()
		self.recycle.assert_not_called()

	def test_live_pid_without_start_time_does_not_authorize_cleanup(self) -> None:
		old = self._stale('a', pid=os.getpid())
		with patch.object(session_reaper, 'kill_process') as kill:
			self._assert_fatal(old, CleanupStage.FMAN_PROCESS, 0)
		kill.assert_not_called()
		self.recycle.assert_not_called()

	def test_launch_sweep_skips_linked_and_unrecognized_directories(self) -> None:
		linked = self._stale('a')
		foreign = self.root / 'foreign-directory'
		linked.rename(foreign)
		linked.mkdir()
		# Exercise the junction guard without requiring Windows symlink privileges.
		with patch.object(Path, 'is_junction', lambda path: path == linked):
			status, launch = self._launch()
		self.assertEqual(0, status, launch)
		self.assertNotIn('cleanup_warnings', launch)
		self.assertTrue((foreign / 'keep').is_file())
		self.assertTrue(linked.is_dir())
		self.recycle.assert_not_called()

	def test_directory_failure_is_fatal_and_keeps_recycle_count(self) -> None:
		old = self._stale('a')
		self.recycle.return_value = self._result(0.1, 3)
		self.remove.side_effect = CleanupStageError(
			CleanupResult(CleanupStage.SESSION_DIRECTORY, 1), 'worker crashed')
		output = self._assert_fatal(old, CleanupStage.SESSION_DIRECTORY, 3)
		self.assertIn('worker crashed', output['error'])

	def _assert_fatal(self, old: Path, stage: str, removed: int) -> dict:
		with patch.object(fman_ui.uuid, 'uuid4') as allocate:
			status, output = self._launch()
		self.assertEqual(1, status, output)
		allocate.assert_not_called()
		self.start.assert_not_called()
		self.assertNotIn('cleanup_warnings', output)
		self.assertNotIn('session_id', output)
		self._assert_diagnostic(output, old, stage, removed)
		self.assertNotIn(str(self.root), json.dumps(output))
		self.assertTrue(old.exists())
		self.assertEqual(old.name, self._read(self.current)['session_id'])
		return output

	def _assert_diagnostic(self, output: dict, old: Path, stage: str,
			removed: int) -> None:
		id_field = 'cleanup_session_id' if 'error' in output else 'session_id'
		self.assertEqual(old.name, output[id_field])
		self.assertEqual(stage, output['cleanup_stage'])
		self.assertGreaterEqual(output['cleanup_elapsed_seconds'], 0)
		self.assertEqual(removed, output['recycle_bin_entries_removed'])
		self.assertTrue(output['retry_command'].endswith(f'close --session {old.name}'))

	def _stale(self, character: str, **fields: object) -> Path:
		root = self.root / (character * 32)
		root.mkdir()
		(root / 'keep').touch()
		session = {'session_id': root.name, 'profile': str(root / 'profile'), **fields}
		session_reaper.write_json_atomic(root / session_reaper.SESSION_FILE, session)
		session_reaper.write_json_atomic(self.current, session)
		return root

	def _launch(self) -> tuple[int, dict]:
		with redirect_stdout(StringIO()) as output:
			status = fman_ui.main(['launch'])
		return status, json.loads(output.getvalue())

	@staticmethod
	def _read(path: Path) -> dict:
		return json.loads(path.read_bytes())

	@staticmethod
	def _result(seconds: float, removed: int = 0) -> CleanupResult:
		return CleanupResult(CleanupStage.RECYCLE_BIN, seconds, removed)

	def _recycle_failure(self, seconds: float, *,
			removed: int = 0) -> CleanupStageError:
		return CleanupStageError(self._result(seconds, removed), 'timed out',
			worker_stopped=True)
