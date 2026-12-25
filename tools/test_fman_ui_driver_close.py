"""Tests for closing a UI driver session and cleaning up its files."""

import json
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import close_command
import fman_ui
import launch_setup
import session_reaper


class FmanUiCloseTest(TestCase):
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
				patch.object(fman_ui, '_current_path', return_value=current_path), \
				patch.object(fman_ui, '_kill_tree'), \
				patch.object(fman_ui, 'close_session', return_value=2) as close_session:
				result = fman_ui._run(SimpleNamespace(action='close'))
			close_session.assert_called_once_with(session_root, session)
		self.assertEqual(
			{'ok': True, 'recycle_bin_entries_removed': 2}, result)
		self.assertFalse(session_root.exists())
		self.assertFalse(current_path.exists())

	def test_close_cleans_session_even_when_recycle_cleanup_fails(self):
		self._assert_close_cleans_files(removed_entries=0)

	def _assert_close_cleans_files(self, removed_entries):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			profile = session_root / 'profile'
			profile.mkdir(parents=True)
			current_path = Path(temp) / 'current.json'
			current_path.write_text('{}', encoding='utf-8')
			session = {'profile': str(profile), 'pid': 123, 'start_time': 1}
			with patch.object(close_command, 'select_session', return_value=session), \
				patch.object(fman_ui, '_current_path', return_value=current_path), \
				patch.object(fman_ui, '_kill_tree'), \
				patch.object(fman_ui, 'close_session',
					return_value=removed_entries):
				result = fman_ui._run(SimpleNamespace(action='close'))
		self.assertEqual({
			'ok': True,
			'recycle_bin_entries_removed': removed_entries,
		}, result)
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
				patch.object(fman_ui, '_kill_tree'), \
				patch.object(fman_ui, 'close_session', return_value=0) as close:
				self.assertEqual(0, fman_ui.main(['close', '--session', own_id]))
			close.assert_called_once_with(root / own_id, session)
			self.assertEqual(other, current.read_text(encoding='utf-8'))

	def test_close_old_format_session_kills_its_process_tree(self):
		if sys.platform == 'darwin':
			self.skipTest('Legacy Mac sessions cannot establish process ownership')
		with TemporaryDirectory() as temp:
			current_path = Path(temp) / 'current.json'
			current_path.write_text('{}', encoding='utf-8')
			session = {'profile': str(Path(temp) / 'session' / 'profile'), 'pid': 123}
			with patch.object(close_command, 'select_session', return_value=session), \
				patch.object(fman_ui, '_current_path', return_value=current_path), \
				patch.object(fman_ui, '_kill_tree') as kill_tree, \
				patch.object(fman_ui, 'close_session') as close_session:
				fman_ui._run(SimpleNamespace(action='close'))
			close_session.assert_called_once_with(
				Path(session['profile']).parent, session)
			kill_tree.assert_called_once_with(123)
			self.assertFalse(current_path.exists())

	def test_mac_close_refuses_to_kill_a_pid_without_start_time(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp) / 'session' / 'profile'
			profile.mkdir(parents=True)
			session = {'profile': str(profile), 'pid': 123}
			with patch.object(fman_ui.sys, 'platform', 'darwin'), \
					patch.object(close_command, 'select_session',
						return_value=session), \
					patch.object(fman_ui.psutil, 'pid_exists', return_value=True), \
					patch.object(fman_ui, '_kill_tree') as kill_tree, \
					patch.object(fman_ui, 'close_session') as close:
				with self.assertRaisesRegex(ValueError, 'process ownership'):
					fman_ui._run(SimpleNamespace(action='close'))
			kill_tree.assert_not_called()
			close.assert_not_called()
			self.assertTrue(profile.exists())

	def test_mac_close_cleans_old_session_when_process_is_gone(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			current = Path(temp) / 'current.json'
			session = {'profile': str(root / 'profile'), 'pid': 123}
			with patch.object(fman_ui.sys, 'platform', 'darwin'), \
					patch.object(close_command, 'select_session',
						return_value=session), \
					patch.object(fman_ui, '_current_path', return_value=current), \
					patch.object(fman_ui.psutil, 'pid_exists', return_value=False), \
					patch.object(fman_ui, '_kill_tree') as kill_tree, \
					patch.object(fman_ui, 'close_session', return_value=0) as close:
				self.assertTrue(fman_ui._run(SimpleNamespace(action='close'))['ok'])
			kill_tree.assert_not_called()
			close.assert_called_once_with(root, session)

	def test_kill_tree_uses_taskkill_on_windows(self):
		with patch.object(fman_ui.os, 'name', 'nt'), \
			patch.object(fman_ui.subprocess, 'run') as run:
			fman_ui._kill_tree(123)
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
		with patch.object(fman_ui.os, 'name', 'posix'), \
			patch.object(fman_ui.psutil, 'Process', return_value=parent):
			fman_ui._kill_tree(123)
		self.assertEqual(['child', 'parent'], order)

	def test_kill_tree_goes_on_past_a_child_that_already_exited(self):
		gone, parent = Mock(), Mock()
		gone.kill.side_effect = fman_ui.psutil.NoSuchProcess(456)
		parent.children.return_value = [gone]
		with patch.object(fman_ui.os, 'name', 'posix'), \
			patch.object(fman_ui.psutil, 'Process', return_value=parent):
			fman_ui._kill_tree(123)
		parent.kill.assert_called_once_with()

	def test_kill_tree_ignores_a_process_that_is_gone(self):
		with patch.object(fman_ui.os, 'name', 'posix'), \
			patch.object(fman_ui.psutil, 'Process',
				side_effect=fman_ui.psutil.NoSuchProcess(123)):
			fman_ui._kill_tree(123)
