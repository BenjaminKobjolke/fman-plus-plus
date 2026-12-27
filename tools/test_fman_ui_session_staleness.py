"""Tests for process killing and stale-session detection in the UI test reaper."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import session_reaper


class SessionStalenessTest(TestCase):
	def test_kill_process_kills_children_then_parent_for_matching_start_time(self):
		calls = []
		child = Mock()
		child.kill.side_effect = lambda: calls.append('child')
		parent = Mock()
		parent.create_time.return_value = 10
		parent.children.return_value = [child]
		parent.kill.side_effect = lambda: calls.append('parent')
		process_class = Mock(return_value=parent)
		with patch.object(session_reaper.psutil, 'Process', process_class), \
			patch.object(session_reaper.psutil, 'wait_procs',
				return_value=([], [])) as wait_procs:
			session_reaper.kill_process(123, 10)
		self.assertEqual(['child', 'parent'], calls)
		wait_procs.assert_called_once_with([child, parent], timeout=5)

	def test_kill_process_ignores_reused_pid_and_missing_process(self):
		process = Mock()
		process.create_time.return_value = 20
		with patch.object(session_reaper.psutil, 'Process', return_value=process):
			session_reaper.kill_process(123, 10)
		process.kill.assert_not_called()
		process.children.assert_not_called()
		with patch.object(session_reaper.psutil, 'Process',
				side_effect=session_reaper.psutil.NoSuchProcess(123)):
			session_reaper.kill_process(123, 10)

	def test_kill_process_reports_owned_process_that_did_not_stop(self):
		process = Mock()
		process.create_time.return_value = 10
		process.children.return_value = []
		with patch.object(session_reaper.psutil, 'Process', return_value=process), \
			patch.object(session_reaper.psutil, 'wait_procs',
				return_value=([], [process])):
			with self.assertRaisesRegex(RuntimeError, 'Could not stop'):
				session_reaper.kill_process(123, 10)

	def test_is_stale_checks_session_age_and_process_identity(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session_file = root / session_reaper.SESSION_FILE
			session_file.write_text(json.dumps({'pid': 1, 'start_time': 10}))
			with patch.object(session_reaper.psutil, 'Process') as process_class:
				process_class.return_value.create_time.return_value = 10
				self.assertFalse(session_reaper.is_stale(root, 100))
				with patch.object(Path, 'stat') as stat:
					stat.return_value.st_mtime = (
						100 - session_reaper.IDLE_LIMIT_SECONDS - 1)
					self.assertTrue(session_reaper.is_stale(root, 100))
					stat.return_value.st_mtime = 100
					process_class.side_effect = session_reaper.psutil.NoSuchProcess(1)
					self.assertTrue(session_reaper.is_stale(root, 100))
					process_class.side_effect = None
					process_class.return_value.create_time.return_value = 12
					self.assertTrue(session_reaper.is_stale(root, 100))

	def test_is_stale_checks_fman_child_when_launcher_has_exited(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			(root / session_reaper.SESSION_FILE).write_text(json.dumps({
				'pid': 1, 'start_time': 10,
				'fman_pid': 2, 'fman_start_time': 20,
			}), encoding='utf-8')
			now = session_reaper.time.time()
			process = Mock(create_time=Mock(return_value=20))
			with patch.object(session_reaper.psutil, 'Process',
					return_value=process) as process_class:
				self.assertFalse(session_reaper.is_stale(root, now))
			self.assertEqual([2], [call.args[0] for call in
				process_class.call_args_list])

	def test_is_stale_uses_folder_mtime_without_session_file(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			with patch.object(Path, 'stat') as stat:
				stat.return_value.st_mtime = 100
				self.assertFalse(session_reaper.is_stale(root, 100))
				stat.return_value.st_mtime = 1
				self.assertTrue(session_reaper.is_stale(root, 1 +
					session_reaper.IDLE_LIMIT_SECONDS + 1))

	def test_is_stale_honors_fresh_restart_marker_only_within_grace_period(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			(root / session_reaper.SESSION_FILE).write_text(
				json.dumps({'pid': 1, 'start_time': 10}))
			marker = root / session_reaper.RESTART_MARKER
			marker.write_text('')
			with patch.object(Path, 'stat') as stat, \
				patch.object(session_reaper.psutil, 'Process',
					side_effect=session_reaper.psutil.NoSuchProcess(1)):
				stat.return_value.st_mtime = 100
				self.assertFalse(session_reaper.is_stale(root, 100))
				stat.return_value.st_mtime = (
					100 - session_reaper.RESTART_GRACE_SECONDS - 1)
				self.assertTrue(session_reaper.is_stale(root, 100))

	def test_reap_stale_closes_only_stale_folders(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			stale, fresh = root / 'stale', root / 'fresh'
			stale.mkdir()
			fresh.mkdir()
			(root / 'current.json').write_text('{}')
			with patch.object(session_reaper, 'is_stale',
					side_effect=lambda path, now: path == stale), \
				patch.object(session_reaper, '_clean_resources') as close:
				session_reaper.reap_stale(root, 100)
		close.assert_called_once_with(stale.parent.resolve() / stale.name, {},
			limits=session_reaper.DEFAULT_CLEANUP_LIMITS)

	def test_watch_closes_stale_session_and_returns_when_folder_disappears(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			root.mkdir()
			with patch.object(session_reaper, 'is_stale', return_value=True), \
				patch.object(session_reaper, '_clean_resources') as close, \
				patch.object(session_reaper.time, 'sleep'):
				session_reaper.watch(root)
			close.assert_called_once_with(root.parent.resolve() / root.name, {},
				limits=session_reaper.DEFAULT_CLEANUP_LIMITS)
			gone = root.parent / 'gone'
			gone.mkdir()
			with patch.object(session_reaper.time, 'sleep',
					side_effect=lambda _seconds: gone.rmdir()), \
				patch.object(session_reaper, '_clean_resources') as close:
				session_reaper.watch(gone)
			close.assert_not_called()

	def test_frozen_process_identity_ignores_python_shell_descendants(self):
		frozen = Mock(pid=20, **{'exe.return_value': r'C:\session\app\fman.exe',
			'create_time.return_value': 30})
		shell = Mock(pid=21, **{'exe.return_value': r'C:\Python\python.exe',
			'create_time.return_value': 31})
		parent = Mock(**{'exe.return_value': r'C:\driver\python.exe',
			'children.return_value': [frozen, shell]})
		with patch.object(session_reaper.psutil, 'Process', return_value=parent):
			self.assertEqual((20, 30), session_reaper.fman_process_identity(
				10, r'C:\session\app\fman.exe'))

	def test_checkout_process_identity_ignores_unrelated_python_descendants(
		self,
	) -> None:
		launch = ['fman/main.py', 'left', 'right']
		interpreter = Mock(spec=session_reaper.psutil.Process, pid=20)
		interpreter.exe.return_value = 'python.exe'
		interpreter.cmdline.return_value = ['python.exe', *launch]
		interpreter.create_time.return_value = 30
		helper = Mock(spec=session_reaper.psutil.Process, pid=21)
		helper.exe.return_value = 'python.exe'
		helper.cmdline.return_value = ['python.exe', 'helper.py']
		helper.create_time.return_value = 31
		launcher = Mock(spec=session_reaper.psutil.Process)
		launcher.cmdline.return_value = ['venv/python.exe', *launch]
		launcher.children.return_value = [interpreter, helper]
		with patch.object(session_reaper.psutil, 'Process', return_value=launcher):
			self.assertEqual((20, 30), session_reaper.fman_process_identity(10))
			launcher.children.return_value = [helper]
			self.assertIsNone(session_reaper.fman_process_identity(10))

	def test_frozen_process_identity_refuses_reused_pid(self):
		process = Mock(**{'exe.return_value': r'C:\session\app\fman.exe',
			'create_time.return_value': 45, 'children.return_value': []})
		with patch.object(session_reaper.psutil, 'Process', return_value=process):
			self.assertIsNone(session_reaper.fman_process_identity(
				10, r'C:\session\app\fman.exe', expected_start_time=40))


if __name__ == '__main__':
	from unittest import main
	main()
