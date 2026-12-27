import json
import os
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
import session_reaper
import test_fman_ui_process_launch


class FmanUiTest(TestCase):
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
				patch.object(os, 'utime') as utime:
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
			'type': 'Quicksearch', 'title': '', 'text': '', 'value': 'blue',
			'buttons': [], 'items': [
				{'title': 'blue', 'hint': '', 'description': 'Blue folder'},
			], 'current_index': 0,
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

	def test_install_plugin_timeout_returns_readable_quicksearch_rows(self):
		dialog = {
			'type': 'Quicksearch', 'title': '', 'text': '', 'value': '',
			'buttons': [], 'items': [
				{'title': 'FmanOutdatedPluginFixture',
					'hint': 'v1.0.0 → v2.0.0 · Update available',
					'description': 'A disposable plugin with a pending update.'},
			], 'current_index': 0,
		}
		args = SimpleNamespace(
			action='command', name='install_plugin', args_json='{}',
			pane=0, settle=500,
		)
		with TemporaryDirectory() as temp:
			session = self._write_session(temp)
			state = {'panes': [{'path': Path(session['left']).as_uri()}]}
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, '_api', side_effect=[
					state, {'dialog': None},
					TimeoutError('timed out'), {'dialog': dialog},
				]) as api:
				self.assertEqual(
					{'running': True, 'dialog': dialog}, fman_ui._run(args))
		self.assertEqual('/v1/dialog', api.call_args.args[2])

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

	def test_launch_readiness_records_the_interpreter_when_the_endpoint_opens(
		self,
	) -> None:
		with TemporaryDirectory() as temp:
			root = Path(temp)
			process = SimpleNamespace(pid=123)
			session = {
				'profile': str(root / 'profile'), 'pid': process.pid, 'start_time': 10}
			with patch.object(fman_ui, 'fman_process_identity',
						side_effect=[None, (456, 11)]), \
					patch.object(fman_ui, '_api', return_value={'ready': True}), \
					patch.object(fman_ui, '_write_session', autospec=True) as write:
				state = fman_ui._wait_for_state(session, process, root / 'fman.log')
			self.assertEqual({'ready': True}, state)
			self.assertEqual(
				(456, 11), (session['fman_pid'], session['fman_start_time']))
			write.assert_called_once_with(session, root)

if __name__ == '__main__':
	main()
