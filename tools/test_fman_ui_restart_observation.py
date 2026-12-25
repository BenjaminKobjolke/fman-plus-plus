"""Tests for how the driver observes fman quitting during a restart."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
from unittest.mock import patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import restart
import session_reaper


class RestartObservationTest(TestCase):
	def setUp(self):
		super().setUp()
		temporary = TemporaryDirectory()
		self.addCleanup(temporary.cleanup)
		self.root = Path(temporary.name)
		self.marker = self.root / session_reaper.RESTART_MARKER

	def _process_session(self, exit_code):
		"""A real process that exits with exit_code when asked to quit."""
		process = subprocess.Popen(
			[sys.executable, '-c',
				'import os; input(); os._exit(%d)' % exit_code],
			stdin=subprocess.PIPE)
		def stop():
			process.kill()
			process.wait()
			process.stdin.close()
		self.addCleanup(stop)
		created = session_reaper.process_start_time(process.pid)
		session = {'profile': str(self.root / 'profile'),
			'pid': process.pid, 'start_time': created}
		# uv's python.exe starts the real interpreter as a child.
		identity = session_reaper.fman_process_identity(process.pid)
		if identity is not None:
			session['fman_pid'], session['fman_start_time'] = identity
		def quit_process(*_args):
			process.stdin.write(b'\n')
			process.stdin.flush()
		return session, quit_process

	@skipUnless(sys.platform == 'win32', 'exit codes are read on Windows only')
	def test_reports_the_exit_code_of_a_process_that_quits(self):
		for exit_code in (0, 3):
			with self.subTest(exit_code=exit_code):
				session, quit_process = self._process_session(exit_code)
				shutdown = restart.observe_stop(session, quit_process)
				self.assertEqual((exit_code, False, None), (
					shutdown.exit_code, shutdown.forced, shutdown.request_error))
				self.assertEqual(session.get('fman_pid', session['pid']),
					shutdown.process.pid)
				self.assertGreaterEqual(shutdown.elapsed_seconds, 0)

	def test_process_that_ignores_quit_is_reported_as_forced(self):
		session, _ = self._process_session(0)
		def refuse(*_args):
			raise URLError('refused')
		with patch.object(restart, 'QUIT_TIMEOUT_SECONDS', .3):
			shutdown = restart.observe_stop(session, refuse)
		self.assertTrue(shutdown.forced)
		self.assertIn('refused', shutdown.request_error)
		self.assertNotEqual(0, shutdown.exit_code)

	def test_dead_process_has_an_unknown_exit_code(self):
		session, quit_process = self._process_session(0)
		restart.observe_stop(session, quit_process)
		shutdown = restart.observe_stop(session, lambda *_args: None)
		self.assertEqual((None, False), (shutdown.exit_code, shutdown.forced))

	def test_stop_for_restart_still_returns_the_session_folder(self):
		session, quit_process = self._process_session(0)
		self.assertEqual(
			self.root, restart.stop_for_restart(session, quit_process))
		self.assertTrue(self.marker.exists())

	def _restart(self, start=lambda *_args: {'ok': True}, on_stopped=None):
		session, quit_process = self._process_session(0)
		return restart.restart_session(session, quit_process, start,
			self.root / 'current.json', on_stopped)

	def test_callback_runs_between_quit_and_start(self):
		events = []
		def start(_session, _root):
			events.append('start')
			return {'ok': True}
		def on_stopped(shutdown):
			self.assertTrue(self.marker.exists())
			events.append(shutdown.forced)
		self.assertEqual({'ok': True}, self._restart(start, on_stopped))
		self.assertEqual([False, 'start'], events)
		self.assertFalse(self.marker.exists())

	def test_marker_is_removed_after_every_error(self):
		def fail(*_args):
			raise RuntimeError('broken')
		with self.assertRaisesRegex(RuntimeError, 'broken'):
			self._restart(on_stopped=fail)
		self.assertFalse(self.marker.exists())
		with self.assertRaisesRegex(RuntimeError, 'broken'):
			self._restart(start=fail)
		self.assertFalse(self.marker.exists())
		with patch.object(restart, '_wait_for_exit', side_effect=fail), \
				self.assertRaisesRegex(RuntimeError, 'broken'):
			self._restart()
		self.assertFalse(self.marker.exists())


if __name__ == '__main__':
	main()
