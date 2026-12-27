"""Exercise that closing a session never touches another session's resources."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from cleanup_stages import CleanupStage
from close_session_case import OTHER_ID, SESSION_ID, CloseSessionCase
import session_cleanup
import session_reaper
import session_select


class CloseOwnershipTest(CloseSessionCase):
	def test_named_close_rejects_a_link_before_reading_session_metadata(self):
		self._write_session()
		self._write_current()
		with (
			patch.object(
				session_cleanup, 'is_linked_session_folder', return_value=True),
			patch.object(session_cleanup, '_read_session_metadata') as read,
		):
			status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(1, status, output)
		self.assertIn('linked', output['error'])
		read.assert_not_called()
		self.recycle.assert_not_called()
		self.assertTrue(self.target.is_dir() and self.current.is_file())

	def test_named_close_refuses_metadata_pointing_at_another_session(self):
		self._write_session()
		other = self._write_session(OTHER_ID)
		self._write_current(OTHER_ID)
		other_file = other / session_reaper.SESSION_FILE
		before = other_file.read_bytes(), self.current.read_bytes()
		for data in (self._data(OTHER_ID),
				{**self._data(SESSION_ID), 'profile': str(other / 'profile')}):
			with self.subTest(data=data):
				session_reaper.write_json_atomic(self.metadata, data)
				status, output = self._cli('close', '--session', SESSION_ID)
				self.assertEqual(1, status, output)
				self.assertIn('metadata', output['error'])
				self.assertEqual(before,
					(other_file.read_bytes(), self.current.read_bytes()))
		self.kill.assert_not_called()
		self.recycle.assert_not_called()

	def test_close_refuses_to_stop_a_different_sessions_virtual_phone(self):
		self._write_session(virtual_phone={'session_id': OTHER_ID})
		self._write_current()
		status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(1, status, output)
		self.assertEqual(CleanupStage.VIRTUAL_PHONE, output['cleanup_stage'])
		self.stop_phone.assert_not_called()
		self.recycle.assert_not_called()
		self.assertTrue(self.target.is_dir() and self.current.is_file())

	def test_close_refuses_to_unmap_a_different_sessions_fixture_drive(self):
		other = self._write_session(OTHER_ID)
		self._write_session(mapped_drive={'letter': 'Z:',
			'path': str(other / 'mapped_drive')})
		self._write_current()
		status, output = self._cli('close', '--session', SESSION_ID)
		self.assertEqual(1, status, output)
		self.assertEqual(CleanupStage.DRIVE_UNMAP, output['cleanup_stage'])
		self.unmap.assert_not_called()
		self.recycle.assert_not_called()
		self.assertTrue(other.is_dir() and self.current.is_file())

	def test_close_absent_id_preserves_other_session_and_current(self):
		other = self._write_session(OTHER_ID)
		self._write_current(OTHER_ID)
		sentinel = other / 'fixture.txt'
		sentinel.write_bytes(b'other session fixture')
		paths = (other / session_reaper.SESSION_FILE, sentinel, self.current)
		before = [path.read_bytes() for path in paths]
		self._assert_already_removed(*self._cli('close', '--session', SESSION_ID))
		self.assertEqual(before, [path.read_bytes() for path in paths])
		self.kill.assert_not_called()

	def test_unqualified_close_stops_resources_owned_by_stale_current(self):
		self._write_current(virtual_phone={'session_id': SESSION_ID})
		self._assert_already_removed(*self._cli('close'))
		self.kill.assert_called_once_with(123, 4.5)
		self.stop_phone.assert_called_once_with({'session_id': SESSION_ID})
		self.unmap.assert_called_once()
		self.assertFalse(self.current.exists() or self.target.exists())

	def test_unqualified_close_uses_session_metadata_instead_of_cached_process(self):
		self._write_session(fman_pid=456, fman_start_time=6.5)
		self._write_current(fman_pid=345, fman_start_time=5.5)
		status, output = self._cli('close')
		self.assertEqual(0, status, output)
		self.kill.assert_called_once_with(456, 6.5)
		self.assertFalse(self.current.exists() or self.target.exists())

	def test_unqualified_close_keeps_stale_ownership_when_stopping_fails(self):
		self._write_current()
		self.kill.side_effect = RuntimeError('stop process failed')
		status, output = self._cli('close')
		self.assertEqual(1, status, output)
		self.assertEqual(CleanupStage.FMAN_PROCESS, output['cleanup_stage'])
		stored = json.loads(self.metadata.read_text(encoding='utf-8'))
		self.assertEqual((123, 4.5), (stored['pid'], stored['start_time']))
		self.assertTrue(self.current.exists())

	def test_unqualified_close_still_requires_an_unambiguous_current(self):
		status, output = self._cli('close')
		self.assertEqual(1, status)
		self.assertIn(session_select.CURRENT_FILE, output['error'])
		self._write_session()
		self._write_session(OTHER_ID)
		self._write_current()
		with patch.object(session_select, 'is_stale', return_value=False):
			status, output = self._cli('close')
		self.assertEqual(1, status)
		self.assertIn('Several fman UI sessions', output['error'])
		self.recycle.assert_not_called()
