"""Tests that session cleanup stops only the session's own virtual phone."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_fman_ui_cleanup_stages import without_real_recycle_bin

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import session_reaper


class SessionVirtualPhoneTest(TestCase):
	def setUp(self):
		self.stage_factory = self.enterContext(without_real_recycle_bin())

	def test_close_session_stops_only_its_virtual_phone_before_removing_storage(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			session = {'pid': 123, 'start_time': 4.5, 'virtual_phone': {
				'session_id': session_root.name, 'storage': str(session_root / 'phone'),
			}}
			(session_root / session_reaper.SESSION_FILE).write_text(
				json.dumps(session), encoding='utf-8')
			with patch.object(session_reaper, 'kill_process'), \
				patch.object(session_reaper.subprocess, 'run') as run:
				session_reaper.close_session(session_root)
		run.assert_called_once_with(
			['cmd', '/c', str(session_reaper.VIRTUAL_MTP_STOP), session_root.name],
			cwd=str(session_reaper.VIRTUAL_MTP_ROOT), check=True,
				capture_output=True, text=True, timeout=120)
		self.assertFalse(session_root.exists())

	def test_failed_virtual_phone_stop_preserves_session_storage(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(json.dumps({
				'pid': 123, 'start_time': 4.5,
				'virtual_phone': {'session_id': session_root.name},
			}), encoding='utf-8')
			stages = self.stage_factory.return_value
			with patch.object(session_reaper, 'kill_process'), \
				patch.object(stages, 'clean_recycle_bin') as clean, \
				patch.object(session_reaper.subprocess, 'run',
					side_effect=session_reaper.subprocess.CalledProcessError(
						1, 'stop.bat', stderr='detach failed')):
				with self.assertRaisesRegex(
						RuntimeError, 'could not stop owned device'):
					session_reaper.close_session(session_root)
			clean.assert_not_called()
			self.assertTrue(session_root.exists())

	def test_stale_session_reaper_stops_its_virtual_phone(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session_root = root / 'session'
			session_root.mkdir()
			(session_root / session_reaper.SESSION_FILE).write_text(json.dumps({
				'pid': 123, 'start_time': 4.5,
				'virtual_phone': {'session_id': session_root.name},
			}), encoding='utf-8')
			with patch.object(session_reaper, 'is_stale', return_value=True), \
				patch.object(session_reaper, 'kill_process'), \
				patch.object(session_reaper.subprocess, 'run') as run:
				session_reaper.reap_stale(root, 100)
		self.assertEqual(session_root.name, run.call_args.args[0][-1])
		self.assertFalse(session_root.exists())
