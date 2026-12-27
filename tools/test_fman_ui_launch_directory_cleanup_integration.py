"""Exercise stale directory cleanup with Windows handles and a real offscreen app."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import partial
import json
from multiprocessing import active_children
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import sleep
from unittest import skipUnless
from unittest.mock import Mock, patch

from test_fman_ui_cleanup_stages import CleanupWorkerCase, fake_recycle_cleanup
from test_fman_ui_launch_cleanup_integration import _fixture_stages, _invoke_driver
import test_fman_ui_launch_directory_cleanup
from test_fman_ui_rename_quit_integration import RenameQuitCase
from test_fman_ui_session_cleanup import _remove_metadata_then_close
from test_fman_ui_session_folder import hold_without_delete_sharing
from bounded_wait import Timing
from cleanup_stages import CleanupStage, CleanupStages
import fman_ui
from launch_cleanup import LaunchCleanupPolicy
import session_folder
import session_reaper
from session_select import CURRENT_FILE, SESSION_FILE


_HELD_FILE = 'held.txt'
_RETRY_MARKER = 'directory-retrying'


def _abandoned_directory(root: Path, character: str) -> Path:
	session = root / (character * 32)
	session.mkdir(parents=True)
	session_reaper.write_json_atomic(session / SESSION_FILE, {
		'session_id': session.name, 'profile': str(session / 'profile'),
		'pid': None, 'fman_pid': None, 'fman_start_time': 1.5,
		'sync_fixture': True, 'sync_fixture_start_id': 'original',
	})
	(session / _HELD_FILE).touch()
	return session


def _remove_and_signal_retry(root: Path) -> None:
	def signal_retry(delay: float) -> None:
		(root.parent / _RETRY_MARKER).touch()
		sleep(delay)

	with patch.object(session_folder, 'sleep', side_effect=signal_retry):
		session_folder.remove_session_folder(root)


@skipUnless(os.name == 'nt', 'Windows delete sharing')
class LaunchDirectoryWorkerTest(CleanupWorkerCase):
	"""Exercise spawned workers against brief and persistent sharing violations."""

	def setUp(self) -> None:
		super().setUp()
		temporary = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.root = temporary / 'fman-ui'
		self.keep = temporary / 'keep'
		self.keep.write_bytes(b'outside session')
		self.current = self.root / CURRENT_FILE

	def test_spawned_directory_worker_retries_a_brief_sharing_denial(self) -> None:
		old = _abandoned_directory(self.root, 'a')
		stages = CleanupStages(remove=_remove_and_signal_retry)
		with ThreadPoolExecutor(max_workers=1) as executor:
			with hold_without_delete_sharing(old / _HELD_FILE):
				pending = executor.submit(stages.remove_session_directory, old)
				marker = self.root / _RETRY_MARKER
				self.assertTrue(Timing(5).phase().wait_until(marker.is_file),
					'The directory worker never retried the locked file.')
				self.assertFalse(pending.done())
				self.assertTrue((old / _HELD_FILE).is_file())
			self.assertIs(CleanupStage.SESSION_DIRECTORY,
				pending.result(timeout=5).stage)
		self.assertFalse(old.exists())

	def test_persistent_locks_leave_named_and_later_launch_retries(self) -> None:
		old, other = (_abandoned_directory(self.root, name) for name in 'ab')
		for path in (old / 'first', other / 'first', self.root / 'keep'):
			path.write_bytes(b'synthetic Recycle Bin entry')
		original = json.loads((old / SESSION_FILE).read_bytes())
		self.current.write_text(json.dumps(original), encoding='utf-8')
		self.enterContext(patch.object(fman_ui, '_root', return_value=self.root))
		self.enterContext(patch.object(fman_ui, 'detached_popen'))
		self.enterContext(patch.object(fman_ui, '_start_fman'))
		self.enterContext(patch.object(fman_ui, 'describe_build', autospec=True,
			return_value=Mock(to_dict=lambda: {})))
		make_stages = partial(CleanupStages, recycle=fake_recycle_cleanup,
			remove=_remove_metadata_then_close)
		stages = self.enterContext(patch.object(session_reaper, 'CleanupStages',
			side_effect=make_stages))
		with ExitStack() as held:
			for stale in (old, other):
				held.enter_context(hold_without_delete_sharing(stale / _HELD_FILE))
			launch = self._assert_success('launch')
			self._assert_launch_warnings(launch, old, other)
			first, second = (call.args[0].recycle_bin_seconds
				for call in stages.call_args_list)
			self.assertEqual(LaunchCleanupPolicy().recycle_bin_seconds, first)
			self.assertLess(second, first)
			self.assertGreater(second, 0)
			pointer = self.current.read_bytes()
			self.assertEqual(launch['session_id'], json.loads(pointer)['session_id'])
			self.assertNotIn(launch['session_id'], (old.name, other.name))
			self._assert_no_workers()
			failed = _invoke_driver('close', '--session', old.name)
			response = json.loads(failed.stdout)
			self.assertEqual(1, failed.returncode, response)
			self.assertEqual(CleanupStage.SESSION_DIRECTORY, response['cleanup_stage'])
			self.assertIn('WinError 32', response['error'])
			retry = json.loads((old / SESSION_FILE).read_bytes())
			self.assertEqual(original, {key: retry[key] for key in original})
			self._assert_no_workers()

		self.assertTrue(self._assert_success('close', '--session', old.name)['ok'])
		already = self._assert_success('close', '--session', old.name)
		self.assertIn('already removed', already['message'])
		self.assertFalse(old.exists())
		self.assertEqual(pointer, self.current.read_bytes())
		self.assertTrue((self.root / launch['session_id'] / SESSION_FILE).is_file())
		self.assertTrue(other.is_dir())
		# The mocked first launch has no app PID. Keep it out of the next sweep.
		with patch.object(session_reaper, 'is_stale',
				side_effect=lambda root, now: root == other):
			later = self._assert_success('launch')
		self.assertNotIn('cleanup_warnings', later)
		self.assertFalse(other.exists())
		self.assertEqual(later['session_id'],
			json.loads(self.current.read_bytes())['session_id'])
		self.assertEqual(b'outside session', self.keep.read_bytes())
		self.assertEqual(b'synthetic Recycle Bin entry',
			(self.root / 'keep').read_bytes())

	def _assert_launch_warnings(self, launch: dict, *stale_roots: Path) -> None:
		warnings = launch['cleanup_warnings']
		self.assertCountEqual([path.name for path in stale_roots],
			[warning['session_id'] for warning in warnings])
		for warning in warnings:
			stale = self.root / warning['session_id']
			self.assertEqual(CleanupStage.SESSION_DIRECTORY, warning['cleanup_stage'])
			self.assertGreaterEqual(warning['cleanup_elapsed_seconds'], 2)
			self.assertLess(warning['cleanup_elapsed_seconds'], 30)
			self.assertIn('WinError 32', warning['message'])
			self.assertEqual(1, warning['recycle_bin_entries_removed'])
			self.assertFalse((stale / 'first').exists())
			self.assertTrue((stale / _HELD_FILE).is_file())
			retry = json.loads((stale / SESSION_FILE).read_bytes())
			self.assertEqual(1, retry['cleanup_recycle_bin_entries_removed'])

	def _assert_no_workers(self) -> None:
		self.assertEqual(self.children, {child.pid for child in active_children()})

	def _assert_success(self, *args: str) -> dict:
		result = _invoke_driver(*args)
		response = json.loads(result.stdout)
		self.assertEqual(0, result.returncode, response)
		return response


@skipUnless(os.name == 'nt', 'Windows driver integration')
class LaunchDirectoryRenameQuitTest(RenameQuitCase):
	"""Verify app readiness and shutdown with a deferred directory cleanup."""

	def test_ready_app_can_rename_and_quit_while_old_session_is_locked(self) -> None:
		old = _abandoned_directory(self._root, 'a')
		spawn = fman_ui.detached_popen

		def spawn_app_only(args: list[str], **kwargs) -> subprocess.Popen | None:
			# Every cleanup here is an explicit test action with a fixture Recycle Bin.
			if Path(args[1]).name == 'session_reaper.py':
				return None
			process = spawn(args, **kwargs)
			self.addCleanup(process.wait, timeout=5)
			return process

		def check_launch(launch: dict) -> None:
			warning, = launch['cleanup_warnings']
			self.assertEqual(old.name, warning['session_id'])
			self.assertNotEqual(old.name, launch['session_id'])
			self.assertEqual(CleanupStage.SESSION_DIRECTORY, warning['cleanup_stage'])
			self.assertIn('WinError 32', warning['message'])
			self.assertTrue((old / SESSION_FILE).is_file())
			self.assertTrue((old / _HELD_FILE).is_file())

		try:
			with hold_without_delete_sharing(old / _HELD_FILE), patch.object(
					fman_ui, 'detached_popen', side_effect=spawn_app_only):
				self._exercise_rename_quit(check_launch)
		finally:
			self._close_session(old.name)
		self.assertFalse(old.exists())

	def _invoke(self, *args: str, timeout: int) -> subprocess.CompletedProcess[str]:
		if args[0] in ('launch', 'close'):
			with patch.dict(os.environ, self._environment), _fixture_stages():
				return _invoke_driver(*args)
		return super()._invoke(*args, timeout=timeout)


DIRECTORY_CLEANUP_TESTS = (
	test_fman_ui_launch_directory_cleanup.LaunchDirectoryCleanupTest,
	LaunchDirectoryWorkerTest,
	LaunchDirectoryRenameQuitTest,
)
