"""Tests for cleanup and stale-session handling in the UI test reaper."""

import json
import re
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from test_fman_ui_cleanup_stages import empty_recycle, without_real_recycle_bin

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from cleanup_stages import CleanupResult, CleanupStage, CleanupStages
import session_folder
import session_reaper


def _unavailable_recycle(_root, _record_removed):
	raise OSError('Recycle Bin unavailable')


def _directory_removal_denied(root):
	object_file = next(root.rglob('object'))
	permission_error = PermissionError('still denied')

	def fail_rmtree(_path, *, onexc):
		onexc(session_folder.os.unlink, str(object_file), permission_error)

	with patch.object(session_folder.shutil, 'rmtree', side_effect=fail_rmtree), \
			patch.object(session_folder.os, 'unlink', side_effect=permission_error):
		session_folder.remove_session_folder(root)


class SessionReaperTest(TestCase):
	def setUp(self):
		self.stage_factory = self.enterContext(without_real_recycle_bin())

	def test_reap_skips_reused_pid_and_clears_its_matching_pointer(self):
		with TemporaryDirectory() as temp:
			root = Path(temp).resolve()
			stale_id, fresh_id = 'a' * 32, 'b' * 32
			stale = root / stale_id
			fresh = root / fresh_id
			current = root / 'current.json'
			for path, pid in ((stale, 123), (fresh, 456)):
				path.mkdir()
				session_reaper.write_json_atomic(path / session_reaper.SESSION_FILE,
					{'session_id': path.name, 'pid': pid, 'start_time': 10})
			session_reaper.write_json_atomic(current, {'session_id': stale_id})
			readonly = self._add_read_only_plugin_object(stale)
			reused = Mock(spec=session_reaper.psutil.Process)
			reused.create_time.return_value = 30
			live = Mock(spec=session_reaper.psutil.Process)
			live.create_time.return_value = 10
			try:
				with patch.object(session_reaper.psutil, 'Process',
						side_effect={123: reused, 456: live}.__getitem__):
					session_reaper.reap_stale(root, session_reaper.time.time())
				self.assertFalse(stale.exists() or current.exists())
				self.assertTrue(fresh.is_dir())
				reused.children.assert_not_called()
				reused.kill.assert_not_called()
				live.kill.assert_not_called()
			finally:
				if readonly.exists():
					readonly.chmod(stat.S_IWRITE)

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
			def close(path, session, *, limits):
				if path == locked:
					session['cleanup_error'] = str(permission_error)
					metadata.write_text(json.dumps(session), encoding='utf-8')
					raise RuntimeError('locked') from permission_error
				path.rmdir()
			with patch.object(session_reaper, 'is_stale', return_value=True), \
				patch.object(session_reaper, '_clean_resources', side_effect=close):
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
			def corrupt_metadata(_path, now):
				metadata.write_text('{', encoding='utf-8')
				return True

			with patch.object(session_reaper, 'is_stale', side_effect=corrupt_metadata):
				session_reaper.reap_stale(root, 100)
			self.assertEqual('{', metadata.read_text(encoding='utf-8'))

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
			self.stage_factory.return_value = CleanupStages(
				recycle=empty_recycle, remove=_directory_removal_denied)

			try:
				with patch.object(session_reaper, 'kill_process'), \
						self.assertRaisesRegex(RuntimeError,
							'session directory removal failed') as failure:
					session_reaper.close_session(session_root)
				stored = json.loads(session_file.read_text(encoding='utf-8'))
				self.assertEqual(str(failure.exception), stored['cleanup_error'])
				self.assertIsInstance(failure.exception.__cause__, PermissionError)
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
				with patch.object(session_reaper, 'is_stale', return_value=True):
					session_reaper.reap_stale(root, 100)
				self.assertFalse(session_root.exists())
			finally:
				if object_file.exists():
					object_file.chmod(stat.S_IWRITE)

	def test_close_session_kills_process_cleans_recycle_bin_and_removes_folder(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps({'pid': 123, 'start_time': 4.5}), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process') as kill_process, \
				patch.object(self.stage_factory.return_value, 'clean_recycle_bin',
					return_value=CleanupResult(CleanupStage.RECYCLE_BIN, 0, 3)), \
				patch.object(session_reaper, 'unmap_session_drive') as unmap:
				removed = session_reaper.close_session(session_root)
			kill_process.assert_called_once_with(123, 4.5)
			unmap.assert_called_once_with({'pid': 123, 'start_time': 4.5},
				limits=session_reaper.DEFAULT_CLEANUP_LIMITS)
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
			with patch.object(session_reaper, 'kill_process') as kill_process:
				session_reaper.close_session(session_root)
			kill_process.assert_called_once_with(456, 6.5)

	def test_close_session_keeps_folder_for_retry_when_recycle_cleanup_fails(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps({'pid': 123, 'start_time': 4.5}), encoding='utf-8')
			self.stage_factory.return_value = CleanupStages(
				recycle=_unavailable_recycle)
			with patch.object(session_reaper, 'kill_process') as kill_process, \
					self.assertRaisesRegex(
						RuntimeError, 'Recycle Bin.*enumeration failed'):
				session_reaper.close_session(session_root)
			kill_process.assert_called_once_with(123, 4.5)
			stored = json.loads((session_root / session_reaper.SESSION_FILE)
				.read_text(encoding='utf-8'))
			self.assertEqual(CleanupStage.RECYCLE_BIN, stored['cleanup_stage'])
			self.assertEqual(123, stored['pid'])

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
			with patch.object(session_reaper, 'kill_process'):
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
				with self.assertRaisesRegex(RuntimeError, 'could not stop') as failure:
					session_reaper.close_session(session_root)
			self.assertTrue(session_root.exists())
			stored = json.loads((session_root / session_reaper.SESSION_FILE)
				.read_text(encoding='utf-8'))
			self.assertEqual(str(failure.exception), stored['cleanup_error'])


if __name__ == '__main__':
	from unittest import main
	main()
