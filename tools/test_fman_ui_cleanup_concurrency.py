"""Exercise competing cleanup commands with an isolated session and child process."""

import json
import multiprocessing
import shutil
from unittest.mock import Mock, patch

from close_session_case import OTHER_ID, SESSION_ID, CloseSessionCase, recycled
from cleanup_stages import CleanupResult, CleanupStage, CleanupStageError, CleanupStages
import fman_ui
import session_reaper


def _close_in_child(session_root, entered, finish, result, *, fail):
	def remove(root):
		if fail:
			(root / session_reaper.SESSION_FILE).unlink()
		else:
			shutil.rmtree(root)
		entered.set()
		if not finish.wait(20):
			raise RuntimeError('Test did not release cleanup.')
		if fail:
			raise CleanupStageError(
				CleanupResult(CleanupStage.SESSION_DIRECTORY, 0), 'simulated denial')
		return CleanupResult(CleanupStage.SESSION_DIRECTORY, 0)

	stages = Mock(spec=CleanupStages)
	stages.clean_recycle_bin.return_value = recycled(3)
	stages.remove_session_directory.side_effect = remove
	with patch.object(fman_ui, '_root', return_value=session_root.parent), \
			patch.object(session_reaper, 'CleanupStages', return_value=stages), \
			patch.object(session_reaper, 'kill_process', autospec=True):
		result.send(fman_ui.main(['close', '--session', session_root.name]))


class CleanupConcurrencyTest(CloseSessionCase):
	def _start_close(self, *, fail):
		context = multiprocessing.get_context('spawn')
		entered = context.Event()
		finish = context.Event()
		result, send = context.Pipe(duplex=False)
		owner = context.Process(target=_close_in_child,
			args=(self.target, entered, finish, send), kwargs={'fail': fail})
		owner.start()
		send.close()
		self.addCleanup(result.close)
		self.addCleanup(self._reap_owner, owner, finish)
		self.assertTrue(entered.wait(10), 'Owner did not reach directory removal.')
		return finish, result

	def _reap_owner(self, owner, finish):
		finish.set()
		owner.join(3)
		if owner.is_alive():
			owner.kill()
			owner.join(3)
		owner.close()

	def _assert_busy(self, *args):
		status, output = self._cli('close', *args)
		self.assertEqual(1, status, output)
		self.assertIn('busy', output['error'].lower())
		self.assertIn('retry', output['error'].lower())

	def _finish_close(self, finish, result, expected):
		finish.set()
		self.assertTrue(result.poll(10), 'Owner did not return a result.')
		self.assertEqual(expected, result.recv())

	def test_absent_root_remains_busy_through_matching_pointer_cleanup(self):
		self._write_session()
		self._write_current()
		pointer = self.current.read_bytes()
		finish, result = self._start_close(fail=False)
		self.assertFalse(self.target.exists())
		self._assert_busy('--session', SESSION_ID)
		self._assert_busy()
		self.assertEqual(pointer, self.current.read_bytes())
		self.recycle.assert_not_called()
		self._finish_close(finish, result, 0)
		self._assert_already_removed(*self._cli('close', '--session', SESSION_ID))
		self.recycle.assert_not_called()
		self.assertFalse(self.target.exists() or self.current.exists())

	def test_partial_cleanup_excludes_sweep_and_preserves_full_retry_record(self):
		fields = {'fman_pid': 456, 'fman_start_time': 6.5, 'sync_fixture': True,
			'sync_fixture_start_id': 'confirmed-start', 'extra': {'kept': [1, 2]}}
		self._write_session(**fields)
		self._write_current()
		pointer = self.current.read_bytes()
		other = self._write_session(OTHER_ID)
		finish, result = self._start_close(fail=True)
		self.assertTrue(self.target.is_dir())
		self.assertFalse(self.metadata.exists())
		self._assert_busy('--session', SESSION_ID)
		with patch.object(session_reaper, 'is_stale', return_value=True):
			session_reaper.reap_stale(self.root, session_reaper.time.time())
		self.assertTrue(self.target.is_dir())
		self.assertFalse(other.exists())
		self.recycle.assert_called_once_with(other)
		self.assertEqual(pointer, self.current.read_bytes())
		self._finish_close(finish, result, 1)
		stored = json.loads(self.metadata.read_text(encoding='utf-8'))
		original = self._data(SESSION_ID, **fields)
		self.assertEqual(original, {key: stored[key] for key in original})
		self.assertEqual(3, stored['cleanup_recycle_bin_entries_removed'])
		self.assertEqual(pointer, self.current.read_bytes())
		status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(0, status, output)
		self.kill.assert_any_call(456, 6.5)
		self.assertFalse(self.target.exists() or self.current.exists())

	def test_watcher_skips_a_busy_target_and_checks_again(self):
		self._write_session()
		self._write_current()
		finish, result = self._start_close(fail=True)
		with patch.object(session_reaper, 'is_stale', return_value=True), \
				patch.object(session_reaper.time, 'sleep') as sleep:
			def advance(_seconds):
				if sleep.call_count == 2:
					self._finish_close(finish, result, 1)
				else:
					self.assertLess(sleep.call_count, 2)

			sleep.side_effect = advance
			session_reaper.watch(self.target)
		self.assertEqual(2, sleep.call_count)
		self.assertEqual(1, self.recycle.call_count)
		self.assertFalse(self.target.exists() or self.current.exists())
