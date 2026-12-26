"""Tests for closing a UI driver session and cleaning up its files."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from test_fman_ui_cleanup_stages import without_real_recycle_bin

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import close_command
from cleanup_stages import CleanupResult, CleanupStage, CleanupStageError
import fman_ui
import launch_setup
import process_launch
import session_reaper


class FmanUiCloseTest(TestCase):
	def test_close_after_fman_exits_does_not_call_http_or_kill_launcher(self):
		with TemporaryDirectory() as temp:
			root = Path(temp).resolve()
			session_id = 'a' * 32
			target = root / session_id
			target.mkdir()
			session = {'session_id': session_id, 'profile': str(target / 'profile'),
				'pid': 123, 'start_time': 1, 'fman_pid': 456, 'fman_start_time': 2}
			session_reaper.write_json_atomic(target / session_reaper.SESSION_FILE,
				session)
			current = root / 'current.json'
			session_reaper.write_json_atomic(current, session)
			with patch.object(fman_ui, '_root', return_value=root), \
					patch.object(fman_ui, '_api',
						side_effect=ConnectionRefusedError) as api, \
					without_real_recycle_bin(), \
					patch.object(session_reaper.psutil, 'Process',
						side_effect=session_reaper.psutil.NoSuchProcess(456)) as proc, \
					redirect_stdout(StringIO()) as output:
				self.assertEqual(0, fman_ui.main(['close', '--session', session_id]))
			api.assert_not_called()
			proc.assert_called_once_with(456)
			self.assertEqual({'ok': True, 'recycle_bin_entries_removed': 0},
				json.loads(output.getvalue()))
			self.assertFalse(target.exists() or current.exists())

	def test_failed_launch_cleanup_removes_read_only_plugin_object(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			object_file = session_root / 'profile' / 'Plugins' / 'User' / \
				'Example' / '.git' / 'objects' / '13' / 'object'
			object_file.parent.mkdir(parents=True)
			object_file.write_text('git object', encoding='utf-8')
			object_file.chmod(object_file.stat().st_mode & ~stat.S_IWRITE)
			try:
				with patch.object(launch_setup, 'unmap_session_drive'):
					self.assertIsNone(launch_setup.cleanup_failed_launch(
						{}, session_root))
				self.assertFalse(session_root.exists())
			finally:
				if object_file.exists():
					object_file.chmod(stat.S_IWRITE)

	def test_failed_launch_preserves_metadata_when_unmapping_fails(self):
		with TemporaryDirectory() as temp:
			root = Path(temp).resolve() / ('a' * 32)
			session = {'session_id': root.name, 'profile': str(root / 'profile'),
				'mapped_drive': {'letter': 'Z:', 'path': str(root / 'mapped_drive')}}
			error = CleanupStageError(CleanupResult(CleanupStage.DRIVE_UNMAP, 0.1),
				'failed (exit code 1)')
			with patch.object(launch_setup, 'unmap_session_drive', side_effect=error):
				self.assertEqual(str(error), launch_setup.cleanup_failed_launch(
					session, root))
			stored = json.loads((root / session_reaper.SESSION_FILE).read_bytes())
			self.assertEqual(session['mapped_drive'], stored['mapped_drive'])
			self.assertEqual(str(error), stored['cleanup_error'])

	def test_close_resolves_partial_launch_and_failed_launch_clears_current(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			current = root / 'current.json'
			args = fman_ui._parser().parse_args(['launch'])
			def fail_after_close(session, session_root):
				active = json.loads(current.read_text(encoding='utf-8'))
				self.assertEqual(session['session_id'], active['session_id'])
				self.assertEqual(session_root, Path(active['profile']).parent)
				fman_ui._run(SimpleNamespace(action='close'))
				raise RuntimeError('startup failed')
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale'), \
				patch.object(fman_ui, '_reserve_port', return_value=12345), \
				patch.object(fman_ui, '_start_fman', side_effect=fail_after_close), \
				patch.object(
					fman_ui, 'close_session', return_value=0
				) as close_session, \
				patch.object(fman_ui.subprocess, 'run') as run:
				with self.assertRaisesRegex(RuntimeError, 'startup failed'):
					fman_ui._launch(args)
			close_session.assert_called_once()
			taskkill_calls = [call.args[0] for call in run.call_args_list
				if call.args and call.args[0][0] == 'taskkill']
			self.assertEqual([], taskkill_calls)
			self.assertFalse(current.exists())

	def test_close_reports_the_number_of_removed_recycle_bin_entries(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			profile = session_root / 'profile'
			profile.mkdir(parents=True)
			current_path = Path(temp) / 'current.json'
			current_path.write_text('{}', encoding='utf-8')
			session = {'profile': str(profile), 'pid': 123, 'start_time': 1}
			with patch.object(close_command, 'select_session', return_value=session), \
				patch.object(fman_ui, '_root', return_value=Path(temp)), \
				patch.object(fman_ui, '_current_path', return_value=current_path), \
				patch.object(fman_ui, 'close_session', return_value=2) as close_session:
				result = fman_ui._run(SimpleNamespace(action='close'))
			close_session.assert_called_once_with(session_root, session)
		self.assertEqual(
			{'ok': True, 'recycle_bin_entries_removed': 2}, result)
		self.assertFalse(session_root.exists())
		self.assertFalse(current_path.exists())

	def test_close_named_session_keeps_another_sessions_current(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			own_id, other_id = 'a' * 32, 'b' * 32
			profile = root / own_id / 'profile'
			profile.mkdir(parents=True)
			session = {'session_id': own_id, 'profile': str(profile)}
			(root / own_id / session_reaper.SESSION_FILE).write_text(
				json.dumps(session), encoding='utf-8')
			current = root / 'current.json'
			other = json.dumps({'session_id': other_id})
			current.write_text(other, encoding='utf-8')
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'close_session', return_value=0) as close:
				self.assertEqual(0, fman_ui.main(['close', '--session', own_id]))
			close.assert_called_once_with(root / own_id, session)
			self.assertEqual(other, current.read_text(encoding='utf-8'))

	def test_close_old_session_requires_ownership_for_a_live_pid(self):
		with TemporaryDirectory() as temp:
			root = Path(temp).resolve()
			session_id = 'a' * 32
			target = root / session_id
			session = {'session_id': session_id,
				'profile': str(target / 'profile'), 'pid': 123}
			session_reaper.write_json_atomic(target / session_reaper.SESSION_FILE,
				session)
			current = root / 'current.json'
			session_reaper.write_json_atomic(current, session)
			with patch.object(fman_ui, '_root', return_value=root), \
					patch.object(session_reaper.psutil, 'pid_exists',
						side_effect=(True, False)), \
					patch.object(session_reaper, 'kill_process') as kill, \
					without_real_recycle_bin():
				args = fman_ui._parser().parse_args(['close', '--session', session_id])
				with self.assertRaisesRegex(RuntimeError, 'process ownership'):
					fman_ui._run(args)
				self.assertTrue(target.is_dir() and current.is_file())
				self.assertTrue(fman_ui._run(args)['ok'])
			kill.assert_not_called()
			self.assertFalse(target.exists() or current.exists())

	def test_kill_tree_uses_taskkill_on_windows(self):
		with patch.object(os, 'name', 'nt'), \
			patch.object(fman_ui.subprocess, 'run') as run:
			process_launch.kill_tree(123)
		run.assert_called_once_with(
			['taskkill', '/PID', '123', '/T', '/F'], check=False,
			stdout=fman_ui.subprocess.DEVNULL,
			stderr=fman_ui.subprocess.DEVNULL)

	def test_kill_tree_kills_children_first_elsewhere(self):
		child, parent = Mock(), Mock()
		parent.children.return_value = [child]
		order = []
		child.kill.side_effect = lambda: order.append('child')
		parent.kill.side_effect = lambda: order.append('parent')
		with patch.object(os, 'name', 'posix'), \
			patch.object(process_launch.psutil, 'Process', return_value=parent):
			process_launch.kill_tree(123)
		self.assertEqual(['child', 'parent'], order)

	def test_kill_tree_goes_on_past_a_child_that_already_exited(self):
		gone, parent = Mock(), Mock()
		gone.kill.side_effect = process_launch.psutil.NoSuchProcess(456)
		parent.children.return_value = [gone]
		with patch.object(os, 'name', 'posix'), \
			patch.object(process_launch.psutil, 'Process', return_value=parent):
			process_launch.kill_tree(123)
		parent.kill.assert_called_once_with()

	def test_kill_tree_ignores_a_process_that_is_gone(self):
		with patch.object(os, 'name', 'posix'), \
			patch.object(process_launch.psutil, 'Process',
				side_effect=process_launch.psutil.NoSuchProcess(123)):
			process_launch.kill_tree(123)
