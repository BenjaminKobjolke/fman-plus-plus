"""Tests for cleanup and stale-session handling in the UI test reaper."""

import json
import re
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import session_reaper


class SessionReaperTest(TestCase):
	def test_reap_skips_locked_session_and_continues(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			locked = root / 'locked'
			locked.mkdir()
			metadata = locked / session_reaper.SESSION_FILE
			metadata.write_text('{}', encoding='utf-8')
			removed = root / 'removed'
			removed.mkdir()
			permission_error = PermissionError('folder is in use')
			def close(path):
				if path == locked:
					session = json.loads(metadata.read_text(encoding='utf-8'))
					session['cleanup_error'] = str(permission_error)
					metadata.write_text(json.dumps(session), encoding='utf-8')
					raise RuntimeError('locked') from permission_error
				path.rmdir()
			with patch.object(session_reaper, 'is_stale', return_value=True), \
				patch.object(session_reaper, 'close_session', side_effect=close):
				session_reaper.reap_stale(root, 100)
			self.assertTrue(locked.exists())
			self.assertEqual('folder is in use',
				json.loads(metadata.read_text(encoding='utf-8'))['cleanup_error'])
			self.assertFalse(removed.exists())

	def test_reap_skips_malformed_sessions_and_preserves_them(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			broken = root / 'broken'
			broken.mkdir()
			metadata = broken / session_reaper.SESSION_FILE
			metadata.write_text('{"pid": 1}\ntrailing', encoding='utf-8')
			original = metadata.read_bytes()
			valid = root / 'valid'
			valid.mkdir()
			with patch.object(session_reaper, 'is_stale',
					side_effect=lambda path, now: path in (broken, valid)):
				session_reaper.reap_stale(root, 100)
			self.assertEqual(original, metadata.read_bytes())
			self.assertFalse(valid.exists())

	def test_close_session_names_corrupt_metadata_path(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			metadata = root / session_reaper.SESSION_FILE
			metadata.write_text('{', encoding='utf-8')
			with self.assertRaisesRegex(RuntimeError, re.escape(str(metadata))):
				session_reaper.close_session(root)

	def test_reap_preserves_expired_malformed_metadata_and_continues(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			broken = root / 'broken'
			broken.mkdir()
			metadata = broken / session_reaper.SESSION_FILE
			metadata.write_text('{', encoding='utf-8')
			original = metadata.read_bytes()
			valid = root / 'valid'
			valid.mkdir()
			session_reaper.reap_stale(root, 10**10)
			self.assertEqual(original, metadata.read_bytes())
			self.assertFalse(valid.exists())

	def test_reap_skips_metadata_corrupted_before_close(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			broken = root / 'broken'
			broken.mkdir()
			metadata = broken / session_reaper.SESSION_FILE
			metadata.write_text('{"pid": 1}', encoding='utf-8')
			with patch.object(session_reaper, 'is_stale', return_value=True), \
				patch.object(session_reaper, 'close_session',
					side_effect=json.JSONDecodeError('bad', '{', 0)):
				session_reaper.reap_stale(root, 100)

	def _add_read_only_plugin_object(self, session_root):
		object_file = session_root / 'profile' / 'Plugins' / 'User' / 'Example' / \
			'.git' / 'objects' / '13' / 'object'
		object_file.parent.mkdir(parents=True)
		object_file.write_text('git object', encoding='utf-8')
		object_file.chmod(object_file.stat().st_mode & ~stat.S_IWRITE)
		return object_file

	def test_close_session_removes_folder_with_read_only_plugin_object(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			object_file = self._add_read_only_plugin_object(session_root)
			try:
				with patch.object(session_reaper, 'cleanup_session', return_value=0):
					self.assertEqual(0, session_reaper.close_session(session_root))
				self.assertFalse(session_root.exists())
			finally:
				if object_file.exists():
					object_file.chmod(stat.S_IWRITE)

	def test_close_session_reports_cleanup_error_after_retry_fails(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			session_file = session_root / session_reaper.SESSION_FILE
			session_file.write_text(json.dumps({'pid': 123, 'start_time': 4.5}),
				encoding='utf-8')
			object_file = self._add_read_only_plugin_object(session_root)
			permission_error = PermissionError('still denied')

			def fail_rmtree(path, *, onexc):
				onexc(session_reaper.os.unlink, str(object_file), permission_error)

			try:
				with patch.object(session_reaper, 'kill_process'), \
					patch.object(session_reaper, 'cleanup_session', return_value=0), \
					patch.object(session_reaper.shutil, 'rmtree',
						side_effect=fail_rmtree), \
					patch.object(session_reaper.os, 'unlink',
						side_effect=PermissionError('still denied')):
					with self.assertRaisesRegex(RuntimeError,
							'Could not remove fman session directory'):
						session_reaper.close_session(session_root)
				self.assertEqual('still denied', json.loads(
					session_file.read_text(encoding='utf-8'))['cleanup_error'])
				self.assertTrue(session_root.exists())
			finally:
				if object_file.exists():
					object_file.chmod(stat.S_IWRITE)

	def test_reap_stale_removes_folder_with_read_only_plugin_object(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session_root = root / 'stale-session'
			session_root.mkdir()
			object_file = self._add_read_only_plugin_object(session_root)
			try:
				with patch.object(session_reaper, 'is_stale', return_value=True), \
					patch.object(session_reaper, 'cleanup_session', return_value=0):
					session_reaper.reap_stale(root, 100)
				self.assertFalse(session_root.exists())
			finally:
				if object_file.exists():
					object_file.chmod(stat.S_IWRITE)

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

	def test_frozen_process_identity_refuses_reused_pid(self):
		process = Mock(**{'exe.return_value': r'C:\session\app\fman.exe',
			'create_time.return_value': 45, 'children.return_value': []})
		with patch.object(session_reaper.psutil, 'Process', return_value=process):
			self.assertIsNone(session_reaper.fman_process_identity(
				10, r'C:\session\app\fman.exe', expected_start_time=40))

	def test_close_session_kills_process_cleans_recycle_bin_and_removes_folder(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps({'pid': 123, 'start_time': 4.5}), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process') as kill_process, \
				patch.object(session_reaper, 'cleanup_session', return_value=3), \
				patch.object(session_reaper, 'unmap_session_drive') as unmap:
				removed = session_reaper.close_session(session_root)
			kill_process.assert_called_once_with(123, 4.5)
			unmap.assert_called_once_with({'pid': 123, 'start_time': 4.5})
			self.assertEqual(3, removed)
			self.assertFalse(session_root.exists())

	def test_close_session_kills_fman_child_instead_of_exited_launcher(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(json.dumps({
				'pid': 123, 'start_time': 4.5,
				'fman_pid': 456, 'fman_start_time': 6.5,
			}), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process') as kill_process, \
				patch.object(session_reaper, 'cleanup_session', return_value=0):
				session_reaper.close_session(session_root)
			kill_process.assert_called_once_with(456, 6.5)

	def test_close_session_removes_folder_when_recycle_cleanup_fails(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps({'pid': 123, 'start_time': 4.5}), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process') as kill_process, \
				patch.object(session_reaper, 'cleanup_session',
					side_effect=OSError('Recycle Bin unavailable')):
				self.assertEqual(0, session_reaper.close_session(session_root))
			kill_process.assert_called_once_with(123, 4.5)
			self.assertFalse(session_root.exists())

	def test_close_session_stops_only_its_virtual_phone_before_removing_storage(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			session = {'pid': 123, 'start_time': 4.5, 'virtual_phone': {
				'session_id': 'phone-123', 'storage': str(session_root / 'phone'),
			}}
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps(session), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process'), \
				patch.object(session_reaper, 'cleanup_session', return_value=0), \
				patch.object(session_reaper.subprocess, 'run') as run:
				session_reaper.close_session(session_root)
		run.assert_called_once_with(
			['cmd', '/c', str(session_reaper.VIRTUAL_MTP_STOP), 'phone-123'], cwd=str(
				session_reaper.VIRTUAL_MTP_ROOT), check=True,
				capture_output=True, text=True, timeout=120)
		self.assertFalse(session_root.exists())

	def test_failed_virtual_phone_stop_preserves_session_storage(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(json.dumps({
				'pid': 123, 'start_time': 4.5,
				'virtual_phone': {'session_id': 'phone-123'},
			}), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process'), \
				patch.object(session_reaper, 'cleanup_session') as cleanup, \
				patch.object(session_reaper.subprocess, 'run',
					side_effect=session_reaper.subprocess.CalledProcessError(
						1, 'stop.bat', stderr='detach failed')):
				with self.assertRaisesRegex(RuntimeError, 'detach failed'):
					session_reaper.close_session(session_root)
			cleanup.assert_not_called()
			self.assertTrue(session_root.exists())

	def test_stale_session_reaper_stops_its_virtual_phone(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session_root = root / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(json.dumps({
				'pid': 123, 'start_time': 4.5,
				'virtual_phone': {'session_id': 'phone-123'},
			}), encoding='utf-8')
			with patch.object(session_reaper, 'is_stale', return_value=True), \
				patch.object(session_reaper, 'kill_process'), \
				patch.object(session_reaper, 'cleanup_session', return_value=0), \
				patch.object(session_reaper.subprocess, 'run') as run:
				session_reaper.reap_stale(root, 100)
		self.assertEqual('phone-123', run.call_args.args[0][-1])
		self.assertFalse(session_root.exists())

	def test_close_session_removes_only_its_session_folder(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			source = root / 'source-build'
			source.mkdir()
			(source / 'fman.exe').write_text('build', encoding='utf-8')
			other = root / 'other-session'
			other.mkdir()
			(other / 'keep.txt').write_text('keep', encoding='utf-8')
			session_root = root / 'owned-session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps({'pid': 123, 'start_time': 4.5}), encoding='utf-8')
			(session_root / 'fixture.txt').write_text('fixture', encoding='utf-8')
			current = root / 'current.json'
			current.write_text('current', encoding='utf-8')
			with patch.object(session_reaper, 'kill_process'), \
				patch.object(session_reaper, 'cleanup_session', return_value=0):
				session_reaper.close_session(session_root)
			self.assertFalse(session_root.exists())
			self.assertTrue(source.joinpath('fman.exe').is_file())
			self.assertEqual('keep', (other / 'keep.txt').read_text())
			self.assertEqual('current', current.read_text())

	def test_close_session_keeps_directory_when_process_will_not_stop(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps({'pid': 123, 'start_time': 4.5}), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process',
					side_effect=RuntimeError('Could not stop owned process')):
				with self.assertRaisesRegex(RuntimeError, 'Could not stop'):
					session_reaper.close_session(session_root)
			self.assertTrue(session_root.exists())
			stored = json.loads((session_root / session_reaper.SESSION_FILE)
				.read_text(encoding='utf-8'))
			self.assertEqual('Could not stop owned process',
				stored['cleanup_error'])


if __name__ == '__main__':
	from unittest import main
	main()
