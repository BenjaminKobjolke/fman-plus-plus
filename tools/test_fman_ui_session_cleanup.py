"""Exercise closing and reaping sessions with real cleanup workers."""

from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from unittest import skipUnless
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from cleanup_stages import CleanupStage, CleanupStages
import fman_ui
import launch_setup
import mapped_drive
import session_reaper
from session_select import CURRENT_FILE
from test_fman_ui_cleanup_stages import (
	CleanupWorkerCase, empty_recycle, fake_recycle_cleanup,
)
from test_fman_ui_session_folder import hold_without_delete_sharing


def _remove_metadata_then_crash(root):
	(root / session_reaper.SESSION_FILE).unlink()
	os._exit(17)


def _remove_metadata_then_close(root):
	(root / session_reaper.SESSION_FILE).unlink()
	session_reaper.remove_session_folder(root)


def _remove_root_then_stall(root):
	session_reaper.remove_session_folder(root)
	Event().wait()


class SessionCleanupIntegrationTest(CleanupWorkerCase):
	def setUp(self):
		super().setUp()
		temp = self.enterContext(TemporaryDirectory())
		self.root = Path(temp).resolve()
		self.session_id = 'a' * 32
		self.target = self.root / self.session_id
		self.target.mkdir()
		self.metadata = self.target / session_reaper.SESSION_FILE
		self.session = {'session_id': self.session_id,
			'profile': str(self.target / 'profile'), 'pid': 123, 'start_time': 1}
		session_reaper.write_json_atomic(self.metadata, self.session)
		for name in ('first', 'second', 'locked'):
			(self.target / name).touch()
		self.keep = self.root / 'keep'
		self.keep.touch()
		self.current = self.root / CURRENT_FILE
		self.enterContext(patch.object(fman_ui, '_root', return_value=self.root))
		self.enterContext(patch.object(session_reaper.psutil, 'Process',
			side_effect=session_reaper.psutil.NoSuchProcess(123)))

	def _cli(self, *args):
		with redirect_stdout(StringIO()) as output:
			status = fman_ui.main(list(args))
		return status, json.loads(output.getvalue())

	def _assert_failed(self, args, stages, stage, message, count):
		started = monotonic()
		with patch.object(session_reaper, 'CleanupStages', return_value=stages):
			status, output = self._cli(*args)
		self.assertEqual(1, status, output)
		self.assertIn(message, output['error'])
		self.assertEqual(stage, output['cleanup_stage'])
		self.assertGreater(output['cleanup_elapsed_seconds'], 0)
		self.assertEqual(count, output['recycle_bin_entries_removed'])
		self.assertLess(monotonic() - started, 5)
		stored = json.loads(self.metadata.read_text(encoding='utf-8'))
		self.assertEqual(self.session, {key: stored[key] for key in self.session})
		self.assertEqual(output['error'], stored['cleanup_error'])
		self.assertEqual(stage, stored['cleanup_stage'])
		self.assertEqual(output['cleanup_elapsed_seconds'],
			stored['cleanup_elapsed_seconds'])
		self.assertEqual(count, stored['cleanup_recycle_bin_entries_removed'])
		self.assertEqual(self.children,
			{child.pid for child in multiprocessing.active_children()})

	def _retry(self, args):
		with patch.object(session_reaper, 'CleanupStages',
				return_value=CleanupStages(self.limits, recycle=empty_recycle)):
			if args[0] == 'close':
				self.assertEqual((0, {'ok': True, 'recycle_bin_entries_removed': 0}),
					self._cli(*args))
			else:
				session_reaper.reap_stale(self.root, session_reaper.time.time())
		self.assertFalse(self.target.exists())

	def test_named_close_stops_recycle_worker_and_preserves_partial_count(self):
		(self.target / 'stall').touch()
		other = self.root / ('b' * 32)
		other.mkdir()
		fixture = other / 'fixture'
		fixture.write_bytes(b'other session')
		session_reaper.write_json_atomic(self.current, {'session_id': other.name})
		pointer = self.current.read_bytes()
		args = ('close', '--session', self.session_id)
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup)
		self._assert_failed(args, stages, CleanupStage.RECYCLE_BIN, 'timed out', 1)
		self.assertFalse((self.target / 'first').exists())
		self.assertTrue((self.target / 'second').is_file())
		self._retry(args)
		self.assertEqual(pointer, self.current.read_bytes())
		self.assertEqual(b'other session', fixture.read_bytes())

	def test_named_close_retries_incomplete_recycle_cleanup(self):
		(self.target / 'removal-error').touch()
		(self.target / 'owned-trash').touch()
		session_reaper.write_json_atomic(self.current, self.session)
		args = ('close', '--session', self.session_id)
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup)
		self._assert_failed(args, stages, CleanupStage.RECYCLE_BIN,
			'owned entry removal failed', 2)
		self.assertTrue(self.current.is_file())
		self.assertTrue((self.target / 'locked').is_file())
		(self.target / 'removal-error').unlink()
		with patch.object(session_reaper, 'CleanupStages', return_value=stages):
			self.assertEqual((0, {'ok': True, 'recycle_bin_entries_removed': 1}),
				self._cli(*args))
		self.assertFalse(self.target.exists())
		self.assertFalse(self.current.exists())

	@skipUnless(os.name == 'nt', 'Windows delete sharing')
	def test_named_close_recovers_metadata_after_persistent_sharing_denial(self):
		self.session.update(fman_pid=4321, fman_start_time=17.5, sync_fixture=True,
			sync_fixture_start_id='original')
		session_reaper.write_json_atomic(self.metadata, self.session)
		session_reaper.write_json_atomic(self.current, self.session)
		args = ('close', '--session', self.session_id)
		limits = replace(self.limits, session_directory_seconds=3.5)
		stages = CleanupStages(limits, recycle=fake_recycle_cleanup,
			remove=_remove_metadata_then_close)
		with hold_without_delete_sharing(self.target / 'locked'):
			self._assert_failed(args, stages, CleanupStage.SESSION_DIRECTORY,
				'WinError 32', 2)
		self.assertTrue(self.current.is_file())
		self._retry(args)
		self.assertFalse(self.current.exists())

	def test_failed_launch_retains_metadata_after_partial_directory_removal(self):
		stages = CleanupStages(self.limits, remove=_remove_metadata_then_crash)
		session_reaper.write_json_atomic(self.current, self.session)
		with patch.object(launch_setup, 'CleanupStages', return_value=stages), \
				patch.object(launch_setup, 'kill_process'):
			error = launch_setup.cleanup_failed_launch(self.session, self.target)
		self.assertIn('session directory removal worker crashed', error)
		stored = json.loads(self.metadata.read_text(encoding='utf-8'))
		self.assertEqual(self.session, {key: stored[key] for key in self.session})
		self.assertEqual(error, stored['cleanup_error'])
		self.assertTrue(self.current.is_file())
		self._retry(('close', '--session', self.session_id))
		self.assertFalse(self.current.exists())

	def test_named_close_restores_metadata_after_directory_worker_crashes(self):
		session_reaper.write_json_atomic(self.current, self.session)
		pointer = self.current.read_bytes()
		args = ('close', '--session', self.session_id)
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup,
			remove=_remove_metadata_then_crash)
		self._assert_failed(args, stages, CleanupStage.SESSION_DIRECTORY,
			'worker crashed', 2)
		self.assertEqual(pointer, self.current.read_bytes())
		self._retry(args)
		self.assertFalse(self.current.exists())

	@skipUnless(os.name == 'nt', 'Windows-only drive mapping')
	def test_named_close_can_retry_after_drive_unmapping_times_out(self):
		mapped_path = self.target / 'mapped_drive'
		self.session['mapped_drive'] = {'letter': 'Z:', 'path': str(mapped_path)}
		session_reaper.write_json_atomic(self.metadata, self.session)
		session_reaper.write_json_atomic(self.current, self.session)
		pointer = self.current.read_bytes()
		args = ('close', '--session', self.session_id)
		stages = CleanupStages(self.limits, recycle=empty_recycle)
		with patch.object(mapped_drive, '_query_dos_device',
				side_effect=(f'\\??\\{mapped_path}', None)), \
				patch.object(mapped_drive.subprocess, 'run',
					side_effect=subprocess.TimeoutExpired('subst', 5)) as subst:
			self._assert_failed(args, stages, CleanupStage.DRIVE_UNMAP, 'timed out', 0)
			self.assertEqual(pointer, self.current.read_bytes())
			self.assertTrue((self.target / 'first').is_file())
			self._retry(args)
		subst.assert_called_once()
		self.assertFalse(self.current.exists())

	def test_stale_reaping_preserves_the_pointer_published_during_cleanup(self):
		other_id = 'b' * 32
		session_reaper.write_json_atomic(self.current, self.session)
		stages = CleanupStages(self.limits, recycle=empty_recycle)
		remove = stages.remove_session_directory

		def remove_after_publish(root):
			session_reaper.write_json_atomic(self.current, {'session_id': other_id})
			return remove(root)

		with patch.object(session_reaper, 'CleanupStages', return_value=stages), \
				patch.object(stages, 'remove_session_directory',
					side_effect=remove_after_publish):
			session_reaper.reap_stale(self.root, session_reaper.time.time())
		self.assertFalse(self.target.exists())
		self.assertEqual({'session_id': other_id},
			json.loads(self.current.read_text(encoding='utf-8')))

	def test_stale_reaping_restores_removed_root_when_worker_stalls(self):
		session_reaper.write_json_atomic(self.current, self.session)
		pointer = self.current.read_bytes()
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup,
			remove=_remove_root_then_stall)
		with patch.object(fman_ui, '_start_fman') as start:
			self._assert_failed(('launch',), stages, CleanupStage.SESSION_DIRECTORY,
				'timed out', 2)
		start.assert_not_called()
		self.assertEqual(pointer, self.current.read_bytes())
		self._retry(('launch',))
		self.assertFalse(self.current.exists())

	def test_stale_reaping_keeps_other_pointer_after_directory_worker_crash(self):
		other_id = 'b' * 32
		session_reaper.write_json_atomic(self.current, {'session_id': other_id})
		pointer = self.current.read_bytes()
		stages = CleanupStages(self.limits, recycle=fake_recycle_cleanup,
			remove=_remove_metadata_then_crash)
		with patch.object(fman_ui, '_start_fman') as start:
			self._assert_failed(('launch',), stages, CleanupStage.SESSION_DIRECTORY,
				'worker crashed', 2)
		start.assert_not_called()
		self._retry(('launch',))
		self.assertEqual(pointer, self.current.read_bytes())
