"""Exercise cleanup of real Windows sync-fixture sessions."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
import json
import os
from pathlib import Path
from subprocess import PIPE, CompletedProcess, Popen, TimeoutExpired
import sys
from time import sleep
from unittest import main, skipUnless
from unittest.mock import patch

import psutil

sys.path.insert(0, str(Path(__file__).resolve().with_name('fman_ui')))
from bounded_wait import Timing
from cleanup_stages import CleanupStage, DEFAULT_CLEANUP_LIMITS
import fman_ui
from fman_ui_sync_test_session import (
	SYNC_CLOSE_TIMEOUT, SYNC_NAMES, SYNC_OBSERVATION_TIMING, SyncFixtureSessionCase,
	result_check_args,
)
from global_hotkey_models import Outcome
from session_cleanup_lock import SessionCleanupBusy, lock_cleanup_path
from session_reaper import SESSION_FILE, WATCH_INTERVAL_SECONDS
from session_select import CURRENT_FILE
from sync_result_check_args import ResultMode
from test_fman_ui_launch_cleanup_integration import _fixture_stages, _invoke_driver
from test_fman_ui_session_folder import hold_without_delete_sharing


@skipUnless(sys.platform == 'win32', 'Windows checkout driver integration')
class SyncFixtureCleanupIntegrationTest(SyncFixtureSessionCase):

	def test_failed_launch_still_closes_reported_session(self) -> None:
		session = '1' * 32
		failed = CompletedProcess([], 1,
			json.dumps({'session_id': session, 'error': 'Startup did not finish.'}), '')
		closed = CompletedProcess([], 0, json.dumps({'ok': True}), '')
		with patch('fman_ui_sync_test_session.subprocess.run', autospec=True,
				side_effect=(failed, closed)) as run:
			with self.assertRaisesRegex(AssertionError, 'Startup did not finish'):
				with self._session():
					self.fail('A failed launch must never start observation.')
		self.assertEqual(2, run.call_count)
		self.assertEqual(['close', '--session', session], run.call_args.args[0][2:])

	def test_failed_observation_closes_only_its_session(self) -> None:
		outside = self._root.parent / 'caller-files'
		outside.mkdir()
		keep = outside / 'keep.txt'
		keep.write_bytes(b'caller data')
		with self._session() as survivor:
			original = self._startup(survivor)
			with self.assertRaisesRegex(
					AssertionError, 'showed a status instead of a dialog'):
				with self._session('--left', str(outside)) as closing:
					state = self._startup(closing)
					owned = self._owned_processes(closing, state['pid'])
					root = self._root / closing
					self.assertTrue((root / 'right').is_dir())
					self._assert_current(closing)
					self._prepare(closing, SYNC_NAMES.SyncScenario.UP_TO_DATE)
					held = self._start_held_sync(closing, 'settings')
					self._call(closing, *result_check_args(
						held, 'settings', ResultMode.DIALOG, 'Settings are up to date'))
			self.assertFalse(root.exists())
			self.assertFalse((self._root / CURRENT_FILE).exists())
			self.assertEqual(b'caller data', keep.read_bytes())
			self.assertEqual(original, self._state(survivor))
			self.assertIsNone(self._call(survivor, 'dialog')['dialog'])
			_, alive = psutil.wait_procs(owned, timeout=WATCH_INTERVAL_SECONDS + 5)
			self.assertFalse(alive, 'Selected session still has an owned process.')
		self.assertFalse((self._root / survivor).exists())

	def test_competing_close_and_transient_delete_sharing(self) -> None:
		with self._session() as session:
			state = self._startup(session)
			root = self._root / session
			metadata = root / SESSION_FILE
			original = json.loads(metadata.read_bytes())
			owned = self._owned_processes(session, state['pid'])
			locked = root / 'right' / 'zz-locked'
			locked.touch()
			with ExitStack() as handle:
				handle.enter_context(hold_without_delete_sharing(locked))
				with self._closing(session) as owner:
					self.assertTrue(SYNC_OBSERVATION_TIMING.phase().wait_until(
						lambda: _cleanup_owned(root)),
						'Close never acquired ownership.')
					contender = self._invoke('close', '--session', session)
					busy = self._read_result(contender)
					self.assertEqual(1, contender.returncode, busy)
					self.assertIn('cleanup is busy. Retry', busy['error'])
					failed = self._close_result(owner)
				self.assertEqual(1, failed.returncode, failed.stdout)
				report = self._read_result(failed)
				self.assertEqual(
					CleanupStage.SESSION_DIRECTORY, report['cleanup_stage'], report)
				self._assert_current(session)
				retry = json.loads(metadata.read_bytes())
				self.assertEqual(original, {key: retry[key] for key in original})

				# Wait for the retry worker to reach the directory with the open file.
				marker = locked.with_name('aa-before-lock')
				marker.touch()
				with self._closing(session) as owner:
					timing = Timing(DEFAULT_CLEANUP_LIMITS.recycle_bin_seconds + 10)
					self.assertTrue(
						timing.phase().wait_until(lambda: not marker.exists()),
						'Retry did not reach directory removal.')
					workers = psutil.Process(owner.pid).children(recursive=True)
					self.assertTrue(workers)
					sleep(.2)
					self.assertIsNone(
						owner.poll(), 'Cleanup finished while the file was open.')
					self.assertTrue(locked.exists())
					handle.close()
					closed = self._close_result(owner)
				response = self._read_result(closed)
				self.assertEqual(0, closed.returncode, response)
				self.assertTrue(response['ok'])
				self.assertFalse(any(worker.is_running() for worker in workers))
			self.assertFalse(root.exists())
			self.assertFalse((self._root / CURRENT_FILE).exists())
			_, alive = psutil.wait_procs(owned, timeout=WATCH_INTERVAL_SECONDS + 5)
			self.assertFalse(alive, 'Selected session still has an owned process.')

	def test_signed_in_sync_after_deferring_a_locked_session(self) -> None:
		keep = self._root.parent / 'keep.txt'
		keep.write_bytes(b'caller data')
		launches: list[dict] = []
		with self._fixture_cleanup(launches), self._session() as old:
			state = self._startup(old)
			root = self._root / old
			metadata = root / SESSION_FILE
			original = json.loads(metadata.read_bytes())
			self.assertEqual(state['start_id'], original['sync_fixture_start_id'])
			locked = root / 'right' / 'zz-locked'
			locked.touch()
			with ExitStack() as handle:
				handle.enter_context(hold_without_delete_sharing(locked))
				failed = self._invoke('close', '--session', old,
					timeout=SYNC_CLOSE_TIMEOUT)
				reply = self._read_result(failed)
				self.assertEqual(1, failed.returncode, reply)
				self.assertEqual(CleanupStage.SESSION_DIRECTORY, reply['cleanup_stage'])
				self.assertEqual(32, reply['cleanup_winerror'])
				self.assertGreaterEqual(reply['cleanup_elapsed_seconds'], 2)
				self._assert_current(old)
				retry = json.loads(metadata.read_bytes())
				self.assertEqual(original, {key: retry[key] for key in original})
				self.assertEqual(32, retry['cleanup_winerror'])

				with self._session('--core-settings',
						'{"sync_result_dialog":false}') as fresh:
					self.assertNotEqual(old, fresh)
					warning, = launches[-1]['cleanup_warnings']
					self.assertEqual(old, warning['session_id'])
					self.assertEqual(CleanupStage.SESSION_DIRECTORY,
						warning['cleanup_stage'])
					self.assertEqual(32, warning['cleanup_winerror'])
					self.assertTrue(locked.is_file())
					self._startup(fresh)
					self._prepare(fresh, SYNC_NAMES.SyncScenario.PLUGINS_CHANGED)
					held = self._start_held_sync(fresh, 'plugins')
					result = self._call(fresh, *result_check_args(held, 'plugins',
						ResultMode.STATUS, 'Plugins sync: 1 added to account'))
					self.assertEqual(Outcome.PASSED, result['status'], result)
					self.assertTrue(result['command_ended'], result)
					self._assert_uploaded_plugin(fresh)

					handle.close()
					self._close(old)
					self.assertFalse(root.exists())
					self._assert_current(fresh)
				self.assertFalse((self._root / fresh).exists())
		self.assertEqual(b'caller data', keep.read_bytes())

	@contextmanager
	def _fixture_cleanup(self, launches: list[dict]) -> Iterator[None]:
		invoke = self._invoke
		spawn = fman_ui.detached_popen

		def spawn_app_only(args, **kwargs):
			# Keep background cleanup from racing the test's named attempts.
			if Path(args[1]).name == 'session_reaper.py':
				return None
			process = spawn(args, **kwargs)
			self.addCleanup(process.wait, timeout=5)
			return process

		def invoke_with_fixture(*args: str, timeout: int = 20) -> CompletedProcess[str]:
			if args[0] not in ('launch', 'close'):
				return invoke(*args, timeout=timeout)
			with patch.dict(os.environ, self._environment):
				result = _invoke_driver(*args)
			if args[0] == 'launch':
				launches.append(self._read_result(result))
			return result

		with _fixture_stages(), patch.object(fman_ui, 'detached_popen',
				side_effect=spawn_app_only), patch.object(self, '_invoke',
				side_effect=invoke_with_fixture):
			yield

	def _assert_current(self, session: str) -> None:
		pointer = json.loads((self._root / CURRENT_FILE).read_bytes())
		self.assertEqual(session, pointer['session_id'])

	def _owned_processes(self, session: str, pid: int) -> list[psutil.Process]:
		root = self._root / session
		metadata = json.loads((root / SESSION_FILE).read_bytes())
		processes = [
			psutil.Process(process_id) for process_id in {pid, metadata['pid']}]
		watchers = [process for process in psutil.process_iter(['cmdline'])
			if (args := process.info['cmdline']) and len(args) >= 3
			and args[-1] == str(root) and Path(args[-2]).name == 'session_reaper.py']
		self.assertTrue(watchers, 'No watcher was found for the selected session.')
		return [*processes, *watchers]

	@contextmanager
	def _closing(self, session: str) -> Iterator[Popen[str]]:
		args = self._driver_command('close', '--session', session)
		with Popen(args, env=self._environment, stdout=PIPE, stderr=PIPE,
				encoding='utf-8') as process:
			try:
				yield process
			finally:
				if process.poll() is None:
					self._close_result(process)

	def _close_result(self, process: Popen[str]) -> CompletedProcess[str]:
		try:
			stdout, stderr = process.communicate(timeout=SYNC_CLOSE_TIMEOUT)
		except TimeoutExpired:
			with suppress(psutil.NoSuchProcess):
				children = psutil.Process(process.pid).children(recursive=True)
				for child in reversed(children):
					with suppress(psutil.NoSuchProcess):
						child.kill()
			process.kill()
			process.communicate(timeout=5)
			raise
		return CompletedProcess(process.args, process.returncode, stdout, stderr)


def _cleanup_owned(root: Path) -> bool:
	try:
		with lock_cleanup_path(root, wait=0):
			return False
	except SessionCleanupBusy:
		return True


if __name__ == '__main__':
	main(verbosity=2)
