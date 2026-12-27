"""Use real cleanup workers with disposable entries and an offscreen fman."""

from contextlib import redirect_stdout
from functools import partial
from io import StringIO
import json
import multiprocessing
from multiprocessing.process import BaseProcess
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import skipUnless
from unittest.mock import Mock, patch

from test_fman_ui_cleanup_stages import CleanupWorkerCase, fake_recycle_cleanup
from test_fman_ui_rename_quit_integration import RenameQuitCase
from cleanup_stages import DEFAULT_CLEANUP_LIMITS, CleanupStage, CleanupStages
import fman_ui
from launch_cleanup import LaunchCleanupPolicy
import session_reaper
from session_select import CURRENT_FILE, SESSION_FILE


def _abandoned_session(root: Path, character: str) -> Path:
	session = root / (character * 32)
	session.mkdir(parents=True)
	session_reaper.write_json_atomic(session / SESSION_FILE,
		{'session_id': session.name, 'profile': str(session / 'profile')})
	for file in ('first', 'second', 'stall'):
		(session / file).touch()
	return session


def _invoke_driver(*args: str) -> subprocess.CompletedProcess[str]:
	with redirect_stdout(StringIO()) as output:
		status = fman_ui.main(list(args))
	return subprocess.CompletedProcess(args, status, output.getvalue(), '')


def _fixture_stages():
	return patch.object(session_reaper, 'CleanupStages',
		side_effect=partial(CleanupStages, recycle=fake_recycle_cleanup))


class LaunchCleanupWorkerTest(CleanupWorkerCase):
	def test_timeout_releases_worker_and_named_close_keeps_new_pointer(self) -> None:
		root = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.keep = root / 'keep'
		self.keep.touch()
		for character in 'ab':
			_abandoned_session(root, character)
		self.enterContext(patch.object(fman_ui, '_root', return_value=root))
		self.enterContext(patch.object(fman_ui, 'detached_popen'))
		self.enterContext(patch.object(fman_ui, 'describe_build', autospec=True,
			return_value=Mock(to_dict=lambda: {})))
		self.enterContext(_fixture_stages())
		start = self.enterContext(patch.object(fman_ui, '_start_fman'))
		started = monotonic()
		# Exercise the kill fallback after giving a real worker the terminate grace.
		with patch.object(BaseProcess, 'terminate', autospec=True) as terminate:
			launched = _invoke_driver('launch')
		elapsed = monotonic() - started
		terminate.assert_called_once()
		launch = json.loads(launched.stdout)
		self.assertEqual(0, launched.returncode, launch)
		budget = LaunchCleanupPolicy().recycle_bin_seconds
		stop = DEFAULT_CLEANUP_LIMITS.worker_stop_seconds
		self.assertLess(elapsed, budget + 2 * stop + 2)
		self.assertEqual(self.children,
			{child.pid for child in multiprocessing.active_children()})
		start.assert_called_once()
		warning, deferred = launch['cleanup_warnings']
		self.assertEqual(CleanupStage.RECYCLE_BIN, warning['cleanup_stage'])
		self.assertGreaterEqual(warning['cleanup_elapsed_seconds'], budget)
		self.assertEqual(1, warning['recycle_bin_entries_removed'])
		self.assertEqual(0, deferred['cleanup_elapsed_seconds'])
		old = root / warning['session_id']
		other = root / deferred['session_id']
		self.assertTrue((other / 'first').is_file())
		self.assertNotEqual(old.name, launch['session_id'])
		self.assertFalse((old / 'first').exists())
		self.assertTrue((old / 'second').is_file())
		retry = json.loads((old / SESSION_FILE).read_bytes())
		self.assertEqual(old.name, retry['session_id'])
		self.assertEqual(1, retry['cleanup_recycle_bin_entries_removed'])
		pointer = (root / CURRENT_FILE).read_bytes()
		self.assertEqual(launch['session_id'], json.loads(pointer)['session_id'])
		(old / 'stall').unlink()
		closed = _invoke_driver('close', '--session', old.name)
		self.assertEqual(0, closed.returncode, closed.stdout)
		self.assertEqual({'ok': True, 'recycle_bin_entries_removed': 1},
			json.loads(closed.stdout))
		self.assertFalse(old.exists())
		self.assertEqual(pointer, (root / CURRENT_FILE).read_bytes())
		self.assertTrue((root / launch['session_id'] / SESSION_FILE).is_file())


@skipUnless(os.name == 'nt', 'Windows driver integration')
class LaunchCleanupRenameQuitTest(RenameQuitCase):
	def test_rename_and_quit_after_deferring_stale_cleanup(self) -> None:
		old = _abandoned_session(self._root, 'a')
		spawn = fman_ui.detached_popen

		def track_process(*args, **kwargs):
			process = spawn(*args, **kwargs)
			self.addCleanup(self._reap_process, process)
			return process

		def check_launch(launch: dict) -> None:
			warning, = launch['cleanup_warnings']
			self.assertEqual(old.name, warning['session_id'])
			self.assertIn('timed out', warning['message'])
			self.assertEqual(1, warning['recycle_bin_entries_removed'])
			self.assertNotEqual(old.name, launch['session_id'])
			self.assertTrue((old / SESSION_FILE).is_file())
			self.assertTrue((old / 'second').is_file())

		try:
			with patch.object(fman_ui, 'detached_popen', side_effect=track_process):
				self._exercise_rename_quit(check_launch)
		finally:
			(old / 'stall').unlink(missing_ok=True)
			self._close_session(old.name)
		self.assertFalse(old.exists())

	def _invoke(self, *args: str, timeout: int) -> subprocess.CompletedProcess[str]:
		if args[0] in ('launch', 'close'):
			# The real driver uses only fixture entries for Recycle Bin work.
			with patch.dict(os.environ, self._environment), _fixture_stages():
				return _invoke_driver(*args)
		return super()._invoke(*args, timeout=timeout)

	@staticmethod
	def _reap_process(process: subprocess.Popen) -> None:
		if process.poll() is None:
			process.terminate()
		process.wait(timeout=5)
