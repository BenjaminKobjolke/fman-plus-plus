"""Exercise cleanup deadlines with spawned workers and disposable files."""

import multiprocessing
from multiprocessing.process import BaseProcess
from errno import EACCES
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

from cleanup_stages import (
	DEFAULT_CLEANUP_LIMITS, CleanupLimits, CleanupStage, CleanupStageError,
	CleanupStages,
)
import recycle_cleanup
from session_cleanup_diagnostics import cleanup_error_response, save_cleanup_failure
import session_reaper


def fake_recycle_cleanup(root, record_removed):
	def entries(_root, **_options):
		for path in (root / 'first', root.parent / 'keep'):
			if path.exists():
				yield SimpleNamespace(original_path=str(path))
		if (root / 'owned-trash').exists():
			path = root / 'locked'
			yield SimpleNamespace(original_path=str(path))
		if (root / 'enumeration-error').exists():
			raise PermissionError(13, 'private enumeration detail', str(root))
		if (root / 'stall').exists():
			Event().wait()
		if (root / 'second').exists():
			yield SimpleNamespace(original_path=str(root / 'second'))

	def remove(entry, **_options):
		path = Path(entry.original_path)
		if path.name == 'locked' and (root / 'removal-error').exists():
			error = PermissionError(13, 'private removal detail', str(path))
			error.winerror = 32
			raise error
		path.unlink()

	bin_module = SimpleNamespace(iter_entries=entries, remove_entry=remove)
	with patch.object(recycle_cleanup, '_is_windows', return_value=True), \
		patch.object(recycle_cleanup, '_load_recycle_bin', return_value=bin_module):
		return recycle_cleanup.cleanup_session(root, record_removed)


def _remove_one_then_crash(root):
	(root / 'first').unlink()
	os._exit(17)


def _remove_one_then_stall(root):
	(root / 'first').unlink()
	Event().wait()


def _fail_directory(root: Path) -> None:
	error = PermissionError(EACCES, 'private directory detail', str(root))
	if (native := (root / 'winerror').read_text()):
		error.winerror = int(native)
	raise error


def empty_recycle(_root, _record_removed):
	return 0


def _slow_recycle(root, record_removed):
	sleep(0.25)
	return fake_recycle_cleanup(root, record_removed)


def without_real_recycle_bin():
	return patch.object(session_reaper, 'CleanupStages',
		return_value=CleanupStages(recycle=empty_recycle))


class CleanupWorkerCase(TestCase):
	def setUp(self):
		self.children = {child.pid for child in multiprocessing.active_children()}
		self.limits = CleanupLimits(recycle_bin_seconds=2, session_directory_seconds=2,
			worker_stop_seconds=0.1)

	def tearDown(self):
		survivors = [child for child in multiprocessing.active_children()
			if child.pid not in self.children]
		for child in survivors:
			child.kill()
			child.join(1)
		self.assertEqual([], survivors)
		self.assertTrue(self.keep.is_file())


class CleanupStagesTest(CleanupWorkerCase):
	def setUp(self):
		super().setUp()
		temporary = self.enterContext(TemporaryDirectory())
		self.root = Path(temporary) / 'session'
		self.root.mkdir()
		self.keep = self.root.parent / 'keep'
		self.keep.touch()
		for name in ('first', 'second', 'locked'):
			(self.root / name).touch()

	def test_recycle_worker_counts_only_successful_session_removals(self):
		stages = CleanupStages(self.limits, recycle=_slow_recycle)
		result = stages.clean_recycle_bin(self.root)
		self.assertIs(CleanupStage.RECYCLE_BIN, result.stage)
		self.assertGreaterEqual(result.elapsed_seconds, 0.25)
		self.assertEqual(2, result.removed_entries)
		self.assertFalse((self.root / 'first').exists())
		self.assertFalse((self.root / 'second').exists())
		self.assertTrue((self.root / 'locked').is_file())

	def test_default_filesystem_budgets(self):
		self.assertEqual(90, DEFAULT_CLEANUP_LIMITS.recycle_bin_seconds)
		self.assertEqual(30, DEFAULT_CLEANUP_LIMITS.session_directory_seconds)

	def test_recycle_enumeration_error_keeps_the_count_so_far(self):
		(self.root / 'enumeration-error').touch()
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup)
		with self.assertRaisesRegex(CleanupStageError, 'enumeration failed') as error:
			stages.clean_recycle_bin(self.root)
		self.assertEqual(1, error.exception.result.removed_entries)
		self.assertNotIn(str(self.root), str(error.exception))
		self.assertTrue((self.root / 'second').is_file())

	def test_recycle_entry_failure_preserves_successes_before_and_after(self):
		(self.root / 'removal-error').touch()
		(self.root / 'owned-trash').touch()
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup)
		with self.assertRaisesRegex(
				CleanupStageError, 'owned entry removal failed') as error:
			stages.clean_recycle_bin(self.root)
		self.assertEqual(2, error.exception.result.removed_entries)
		self.assertIn('WinError 32', str(error.exception))
		self.assertNotIn('private removal detail', str(error.exception))
		self.assertTrue((self.root / 'locked').is_file())
		self.assertFalse((self.root / 'second').exists())

	def test_recycle_timeout_reports_completed_removals_and_reaps_worker(self):
		(self.root / 'stall').touch()
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup)
		started = monotonic()
		with self.assertRaisesRegex(
				CleanupStageError, 'Recycle Bin.*timed out') as error:
			stages.clean_recycle_bin(self.root)
		self.assertLess(monotonic() - started, 5)
		self.assertEqual(1, error.exception.result.removed_entries)
		self.assertFalse((self.root / 'first').exists())
		self.assertTrue((self.root / 'second').is_file())

	def test_directory_worker_handles_read_only_entries_and_an_absent_root(self):
		locked = self.root / 'locked'
		locked.chmod(locked.stat().st_mode & ~stat.S_IWRITE)
		stages = CleanupStages(self.limits)
		result = stages.remove_session_directory(self.root)
		self.assertIs(CleanupStage.SESSION_DIRECTORY, result.stage)
		self.assertFalse(self.root.exists())
		stages.remove_session_directory(self.root)

	def test_directory_worker_reports_a_crash_after_partial_removal(self):
		stages = CleanupStages(self.limits, remove=_remove_one_then_crash)
		with self.assertRaisesRegex(
				CleanupStageError, 'session directory.*exit code 17'):
			stages.remove_session_directory(self.root)
		self.assertFalse((self.root / 'first').exists())
		self.assertTrue((self.root / 'second').is_file())

	def test_directory_worker_preserves_native_error_evidence(self):
		stages = CleanupStages(self.limits, remove=_fail_directory)
		for code in (32, 33, None):
			with self.subTest(code=code):
				(self.root / 'winerror').write_text('' if code is None else str(code))
				with self.assertRaises(CleanupStageError) as error:
					stages.remove_session_directory(self.root)
				failure = error.exception
				self.assertEqual(code, failure.winerror)
				self.assertEqual(code, failure.result.winerror)
				self.assertIs(True, failure.worker_stopped)
				self.assertNotIn('private directory detail', str(failure))
				self.assertEqual(code is not None, 'WinError' in str(failure))
				if code is not None:
					self.assertIn(f'WinError {code}', str(failure))
				metadata = self.root / session_reaper.SESSION_FILE
				# Retry records may already contain the previous attempt's error number.
				previous = (json.loads(metadata.read_bytes())
					if metadata.exists() else {})
				save_cleanup_failure(metadata, previous, failure)
				for fields in (cleanup_error_response(failure),
						json.loads(metadata.read_bytes())):
					if code is None:
						self.assertNotIn('cleanup_winerror', fields)
					else:
						self.assertEqual(code, fields['cleanup_winerror'])

	def test_directory_worker_reports_a_timeout_after_partial_removal(self):
		stages = CleanupStages(self.limits, remove=_remove_one_then_stall)
		started = monotonic()
		with patch.object(BaseProcess, 'terminate', autospec=True) as terminate:
			with self.assertRaisesRegex(
					CleanupStageError, 'session directory.*timed out') as error:
				stages.remove_session_directory(self.root)
		terminate.assert_called_once()
		self.assertNotIn('could not stop', str(error.exception))
		self.assertLess(monotonic() - started, 5)
		self.assertFalse((self.root / 'first').exists())
		self.assertTrue((self.root / 'second').is_file())
