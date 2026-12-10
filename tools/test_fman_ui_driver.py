import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest import main
from unittest.mock import call, patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
import fixtures
import session_reaper
import test_fman_ui_process_launch


class FmanUiTest(TestCase):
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

	def _write_session(self, temp):
		root = Path(temp) / 'fman-ui'
		left = root / 'left'
		right = root / 'right'
		left.mkdir(parents=True)
		right.mkdir()
		session = {'session_id': 'x', 'pid': 1, 'port': 1,
			'token_path': str(root / 'profile' / 'token'),
			'profile': str(root / 'profile'),
			'left': str(left), 'right': str(right)}
		Path(session['token_path']).parent.mkdir(parents=True)
		Path(session['token_path']).write_text('token')
		root.mkdir(exist_ok=True)
		(root / 'current.json').write_text(json.dumps(session))
		return session

	def test_close_reports_the_number_of_removed_recycle_bin_entries(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			profile = session_root / 'profile'
			profile.mkdir(parents=True)
			current_path = Path(temp) / 'current.json'
			current_path.write_text('{}', encoding='utf-8')
			session = {'profile': str(profile), 'pid': 123}
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_current_path', return_value=current_path), \
				patch.object(fman_ui, 'close_session', return_value=2) as close_session:
				result = fman_ui._run(SimpleNamespace(action='close'))
			close_session.assert_called_once_with(session_root)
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
			session = {'profile': str(profile), 'pid': 123}
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_current_path', return_value=current_path), \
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
				patch.object(fman_ui, 'close_session', return_value=0) as close:
				self.assertEqual(0, fman_ui.main(['close', '--session', own_id]))
			close.assert_called_once_with(root / own_id)
			self.assertEqual(other, current.read_text(encoding='utf-8'))

	def test_close_old_format_session_falls_back_to_taskkill(self):
		with TemporaryDirectory() as temp:
			current_path = Path(temp) / 'current.json'
			current_path.write_text('{}', encoding='utf-8')
			session = {'profile': str(Path(temp) / 'session' / 'profile'), 'pid': 123}
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_current_path', return_value=current_path), \
				patch.object(fman_ui, 'close_session') as close_session, \
				patch.object(fman_ui.subprocess, 'run') as run:
				fman_ui._run(SimpleNamespace(action='close'))
			close_session.assert_called_once_with(Path(session['profile']).parent)
			run.assert_called_once_with(
				['taskkill', '/PID', '123', '/T', '/F'], check=False,
				stdout=fman_ui.subprocess.DEVNULL,
				stderr=fman_ui.subprocess.DEVNULL)
			self.assertFalse(current_path.exists())

	def test_driver_command_touches_session_file_before_api_call(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp) / 'profile'
			profile.mkdir()
			session_root = profile.parent
			session_file = session_root / session_reaper.SESSION_FILE
			session_file.write_text('{}')
			session = {'profile': str(profile)}
			args = SimpleNamespace(action='state')
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_api', return_value={'ok': True}) as api, \
				patch.object(fman_ui.os, 'utime') as utime:
				self.assertEqual({'ok': True}, fman_ui._run(args))
			utime.assert_called_once_with(session_file, None)
			api.assert_called_once()

	def test_driver_reports_refused_connection_with_session_details(self):
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			session.update({
				'pid': 1, 'start_time': 10,
				'fman_pid': 1234, 'fman_start_time': 10,
				'session_id': 'session-x', 'port': 8765,
			})
			Path(session['profile']).parent.joinpath('fman.log').write_text(
				'last line', encoding='utf-8')
			process_launch = test_fman_ui_process_launch.process_launch
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_api', side_effect=URLError(
					ConnectionRefusedError('connection refused'))), \
				patch.object(process_launch.psutil, 'Process',
					side_effect=process_launch.psutil.NoSuchProcess(1234)):
				with patch('sys.stdout') as stdout:
					self.assertEqual(1, fman_ui.main(['state']))
				message = ''.join(call.args[0] for call in stdout.write.call_args_list)
		self.assertIn('session-x', message)
		self.assertIn('last line', message)

	def test_driver_refuses_all_fenced_actions_outside_session_fixtures(self):
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			state = {'panes': [{'path': 'file:///D:/DigitalOcean'}]}
			cases = (
				SimpleNamespace(action='keys', chords=['A'], settle=0),
				SimpleNamespace(action='key-down', modifier='Shift', settle=0),
				SimpleNamespace(action='key-up', modifier='Shift', settle=0),
				SimpleNamespace(action='type', text='unsafe', settle=0),
				SimpleNamespace(action='click', file=None, x=1, y=2, pane=0,
					right=False, double=False, settle=0),
				SimpleNamespace(action='drag', x=1, y=2, to_x=3, to_y=4,
					settle=0),
				SimpleNamespace(action='command', name='new_folder',
					args_json='{}', pane=0, settle=0),
				SimpleNamespace(action='keys', chords=['Escape', 'A'], settle=0),
			)
			for args in cases:
				with self.subTest(action=args.action,
						chords=getattr(args, 'chords', None)), \
					patch.object(fman_ui, '_read_current', return_value=session), \
					patch.object(fman_ui, '_api', return_value=state) as api:
					with self.assertRaisesRegex(RuntimeError, 'outside'):
						fman_ui._run(args)
					api.assert_called_once_with(
						session, 'GET', '/v1/state')

	def test_driver_allows_single_escape_without_reading_state(self):
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			args = SimpleNamespace(action='keys', chords=['Escape'], settle=0)
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_api', return_value={'ok': True}) as api:
				self.assertEqual({'ok': True}, fman_ui._run(args))
		api.assert_called_once_with(session, 'POST', '/v1/keys',
			{'keys': ['Escape']})

	def test_key_down_and_up_are_fenced_driver_commands(self):
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			state = {'panes': [{'path': Path(session['left']).as_uri()}]}
			for action, payload in (
				('key-down', {'key_down': 'Shift'}),
				('key-up', {'key_up': 'Shift'}),
			):
				args = fman_ui._parser().parse_args(
					[action, 'Shift', '--settle', '0'])
				with self.subTest(action=action), \
					patch.object(fman_ui, '_read_current', return_value=session), \
					patch.object(fman_ui, '_api', side_effect=[
						state, {'ok': True},
					]) as api, patch.object(fman_ui, '_settle'):
					self.assertEqual({'ok': True}, fman_ui._run(args))
				self.assertEqual([
					call(session, 'GET', '/v1/state'),
					call(session, 'POST', '/v1/keys', payload),
				], api.call_args_list)


	def test_command_timeout_reports_an_open_dialog(self):
		dialog = {
			'type': 'MessageBox', 'title': 'Confirm', 'text': 'Continue?',
			'buttons': ['&Yes', '&No'],
		}
		args = SimpleNamespace(
			action='command', name='move_to_trash', args_json='{}',
			pane=0, settle=500,
		)
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			state = {'panes': [{'path': Path(session['left']).as_uri()}]}
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_api', side_effect=[
					state, {'dialog': None},
					URLError(TimeoutError('timed out')), {'dialog': dialog},
				]) as api:
				self.assertEqual(
					{'running': True, 'dialog': dialog}, fman_ui._run(args))
		self.assertEqual('/v1/dialog', api.call_args.args[2])
		self.assertEqual(4, api.call_count)

	def test_command_timeout_without_a_dialog_keeps_the_timeout_error(self):
		args = SimpleNamespace(
			action='command', name='move_to_trash', args_json='{}',
			pane=0, settle=500,
		)
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			state = {'panes': [{'path': Path(session['left']).as_uri()}]}
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_api', side_effect=[
					state, {'dialog': None},
					TimeoutError('timed out'), {'dialog': None},
				]):
				with self.assertRaisesRegex(TimeoutError, 'timed out'):
					fman_ui._run(args)

	def test_dialog_subcommand_reads_the_active_dialog(self):
		args = fman_ui._parser().parse_args(['dialog'])
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value={'dialog': None}) as api:
			self.assertEqual({'dialog': None}, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/dialog')

	def test_parser_exposes_opt_in_mapped_drive_and_read_check(self):
		launch = fman_ui._parser().parse_args(['launch', '--mapped-drive'])
		self.assertTrue(launch.mapped_drive)
		self.assertTrue(fman_ui._parser().parse_args(
			['launch', '--virtual-phone']).virtual_phone)
		self.assertEqual('read-check',
			fman_ui._parser().parse_args(['read-check']).action)

	def test_virtual_phone_launch_starts_helper_and_saves_instance_metadata(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			current = root / 'current.json'
			args = fman_ui._parser().parse_args(['launch', '--virtual-phone'])
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale'), \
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

	def test_virtual_phone_launch_failure_stops_helper_before_removing_storage(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			args = fman_ui._parser().parse_args(['launch', '--virtual-phone'])
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale'), \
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

	def test_virtual_phone_cleanup_failure_reports_both_errors_and_keeps_storage(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			args = fman_ui._parser().parse_args(['launch', '--virtual-phone'])
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale'), \
				patch.object(fman_ui, '_reserve_port', return_value=12345), \
				patch.object(fman_ui.subprocess, 'run'), \
				patch.object(fman_ui, 'stop_virtual_phone',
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

	def test_mapped_drive_launch_failure_removes_its_mapping(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui.os, 'name', 'nt'), \
				patch.object(fman_ui, 'map_drive', return_value=SimpleNamespace(
					letter='Z:', path=root / 'session' / 'mapped_drive'
				)) as map_drive, \
				patch.object(fman_ui, '_start_fman',
					side_effect=RuntimeError('launch failed')), \
				patch.object(fman_ui, 'unmap_session_drive') as unmap:
				args = fman_ui._parser().parse_args(['launch', '--mapped-drive'])
				with self.assertRaisesRegex(RuntimeError, 'launch failed'):
					fman_ui._launch(args)
		self.assertEqual(1, map_drive.call_count)
		unmap.assert_called_once()
		self.assertEqual('Z:', unmap.call_args.args[0]['mapped_drive']['letter'])
		self.assertFalse(map_drive.call_args.args[0].exists())

	def test_viewer_subcommand_reads_the_selected_pane(self):
		args = fman_ui._parser().parse_args(['viewer', '--pane', '1'])
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value={'viewer': None}) as api:
			self.assertEqual({'viewer': None}, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/viewer?pane=1')

	def test_links_subcommand_reads_captured_urls_without_a_pane_fence(self):
		args = fman_ui._parser().parse_args(['links'])
		result = {'opened_urls': [], 'status_messages': []}
		with patch.object(fman_ui, '_read_current', return_value={}), \
			patch.object(fman_ui, '_api', return_value=result) as api:
			self.assertEqual(result, fman_ui._run(args))
		api.assert_called_once_with({}, 'GET', '/v1/links')

	def test_native_windows_commands_are_read_only_and_unfenced(self):
		for command, method, path, payload, result in (
			('native-windows', 'GET', '/v1/native-windows', None, {'windows': []}),
			('close-native-windows', 'POST', '/v1/native-windows/close', {},
				{'closed': 1}),
		):
			with self.subTest(command=command), \
				patch.object(fman_ui, '_read_current', return_value={}), \
				patch.object(fman_ui, '_api', return_value=result) as api:
				self.assertEqual(0, fman_ui.main([command]))
			api.assert_called_once_with(
				{}, method, path, *(() if payload is None else (payload,)),
			)

	def test_window_accepts_position_and_screen_options(self):
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			for options, expected in (
				(['--y', '200'], {'width': 1280, 'height': 768, 'y': 200}),
				(['--screen', '1'], {'width': 1280, 'height': 768, 'screen': 1}),
			):
				with self.subTest(options=options), \
					patch.object(fman_ui, '_read_current', return_value=session), \
					patch.object(fman_ui, '_api', return_value={'width': 1280}) as api:
					self.assertEqual(0, fman_ui.main(['window'] + options))
				self.assertEqual(expected, api.call_args.args[3])

	def test_screen_screenshot_uses_screen_scope_without_resizing(self):
		with TemporaryDirectory() as temp:
			path = Path(temp) / 'screen.png'
			data = b'\x89PNG\r\n\x1a\n' + b'\x00' * 4 + b'IHDR' + \
				(1600).to_bytes(4, 'big') + (900).to_bytes(4, 'big') + b'\x00' * 20
			with patch.object(fman_ui, '_read_current', return_value={}), \
				patch.object(fman_ui, '_api', return_value=data) as api:
				self.assertEqual(0, fman_ui.main([
					'screenshot', '--screen', str(path)]))
			self.assertEqual(('GET', '/v1/screenshot?scope=screen'),
				api.call_args.args[1:3])
			self.assertEqual(data, path.read_bytes())

	def test_launch_wait_timeout_kills_process_and_includes_log_tail(self):
		with TemporaryDirectory() as temp:
			log = Path(temp) / 'fman.log'
			log.write_text('last log line\n')
			process = SimpleNamespace(
				pid=123,
				poll=lambda: None,
			)
			with patch.object(fman_ui.time, 'monotonic', side_effect=[0, 61]), \
				patch.object(fman_ui.time, 'sleep'), \
				patch.object(fman_ui, '_api', side_effect=OSError('not ready')), \
				patch.object(fman_ui, 'kill_process') as kill_process:
				with self.assertRaisesRegex(RuntimeError, 'last log line'):
					fman_ui._wait_for_state({'start_time': 10}, process, log)
			kill_process.assert_called_once_with(process.pid, 10)

if __name__ == '__main__':
	main()
