"""Tests for mapped-drive and virtual-phone sessions of the UI driver."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fixtures
import fman_ui
from launch_cleanup import StaleSweepResult
import launch_setup


class FmanUiDeviceTest(TestCase):
	def test_parser_exposes_opt_in_mapped_drive_and_read_check(self):
		launch = fman_ui._parser().parse_args(['launch', '--mapped-drive'])
		self.assertTrue(launch.mapped_drive)
		self.assertTrue(fman_ui._parser().parse_args(
			['launch', '--virtual-phone']).virtual_phone)
		self.assertEqual('read-check',
			fman_ui._parser().parse_args(['read-check']).action)

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_virtual_phone_launch_starts_helper_and_saves_instance_metadata(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			current = root / 'current.json'
			args = fman_ui._parser().parse_args(['launch', '--virtual-phone'])
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
				patch.object(fman_ui, '_reserve_port', return_value=12345), \
				patch.object(fman_ui.subprocess, 'run') as run, \
				patch.object(fman_ui, '_start_fman', return_value={'ok': True}), \
				patch.object(fman_ui, 'detached_popen'), \
				patch.object(fman_ui, '_current_path', return_value=current):
				session = fman_ui._launch(args)
			self.assertEqual(session['session_id'],
				session['virtual_phone']['session_id'])
			self.assertTrue(Path(
				session['virtual_phone']['storage']).is_dir())
			helper_calls = [call.args[0] for call in run.call_args_list
				if call.args[0][:2] == ['cmd', '/c']]
			self.assertEqual(['cmd', '/c', 'start.bat', session['session_id'],
				session['virtual_phone']['storage']],
				[Path(arg).name if index == 2 else arg
					for index, arg in enumerate(helper_calls[0])])
			self.assertEqual(session,
				json.loads(current.read_text(encoding='utf-8')))

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_virtual_phone_launch_failure_stops_helper_before_removing_storage(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			args = fman_ui._parser().parse_args(['launch', '--virtual-phone'])
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
				patch.object(fman_ui, '_reserve_port', return_value=12345), \
				patch.object(fman_ui.subprocess, 'run') as run, \
				patch.object(fman_ui, '_start_fman',
					side_effect=RuntimeError('fman launch failed')), \
				patch.object(fman_ui, 'detached_popen'):
				with self.assertRaisesRegex(RuntimeError, 'fman launch failed'):
					fman_ui._launch(args)
		helper_calls = [call.args[0] for call in run.call_args_list
			if call.args[0][:2] == ['cmd', '/c']]
		self.assertEqual(['start.bat', 'stop.bat'],
			[Path(args[2]).name for args in helper_calls])
		self.assertEqual(helper_calls[0][3], helper_calls[1][3])
		self.assertFalse(root.exists())

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_virtual_phone_cleanup_failure_reports_both_errors_and_keeps_storage(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			args = fman_ui._parser().parse_args(['launch', '--virtual-phone'])
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
				patch.object(fman_ui, '_reserve_port', return_value=12345), \
				patch.object(fman_ui.subprocess, 'run'), \
				patch.object(launch_setup, 'stop_virtual_phone',
					side_effect=RuntimeError('phone cleanup failed')), \
				patch.object(fman_ui, '_start_fman',
					side_effect=RuntimeError('fman launch failed')), \
				patch.object(fman_ui, 'detached_popen'):
				with self.assertRaisesRegex(RuntimeError,
					'fman launch failed; phone cleanup failed'):
					fman_ui._launch(args)
			self.assertTrue(root.exists())
			session = json.loads(next(root.glob('*/session.json')).read_text(
				encoding='utf-8'))
			self.assertEqual('phone cleanup failed',
				session['virtual_phone_cleanup_error'])

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_read_check_opens_the_mapped_fixture_and_verifies_receipt(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			profile = root / 'profile'
			profile.mkdir(parents=True)
			session = {
				'profile': str(profile), 'left': 'Z:\\', 'right': str(root / 'right'),
				'mapped_drive_root': 'Z:\\',
				'mapped_drive_file': 'Z:\\mapped_drive.txt',
			}
			def api(_session, method, path, payload=None):
				if path == '/v1/state':
					return {'panes': [{'path': 'file:///Z:/'}]}
				if path == '/v1/dialog':
					return {'dialog': None}
				if path == '/v1/command':
					(root / fixtures.MAPPED_DRIVE_RECEIPT).write_text(json.dumps({
						'file': fixtures.MAPPED_DRIVE_FILE,
						'path': session['mapped_drive_file'],
						'content': fixtures.MAPPED_DRIVE_CONTENT,
					}), encoding='utf-8')
				return {'ok': True}
			args = SimpleNamespace(action='read-check')
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_api', side_effect=api):
				result = fman_ui._run(args)
		self.assertEqual({
			'ok': True,
			'file': fixtures.MAPPED_DRIVE_FILE,
			'content': fixtures.MAPPED_DRIVE_CONTENT,
		}, result)

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_mapped_drive_launch_failure_removes_its_mapping(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(os, 'name', 'nt'), \
				patch.object(fman_ui, 'map_drive', return_value=SimpleNamespace(
					letter='Z:', path=root / 'session' / 'mapped_drive'
				)) as map_drive, \
				patch.object(fman_ui, '_start_fman',
					side_effect=RuntimeError('launch failed')), \
				patch.object(launch_setup, 'unmap_session_drive') as unmap:
				args = fman_ui._parser().parse_args(['launch', '--mapped-drive'])
				with self.assertRaisesRegex(RuntimeError, 'launch failed'):
					fman_ui._launch(args)
		self.assertEqual(1, map_drive.call_count)
		unmap.assert_called_once()
		self.assertEqual('Z:', unmap.call_args.args[0]['mapped_drive']['letter'])
		self.assertFalse(map_drive.call_args.args[0].exists())
