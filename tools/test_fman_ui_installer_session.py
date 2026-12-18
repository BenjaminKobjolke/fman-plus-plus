"""Tests for the isolated Windows installer session flow."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import installer_session
import installer_waiter

from test_fman_ui_installer import FakeRegistry
import installer_processes


@skipUnless(os.name == 'nt', 'The installer session is Windows-only')
class InstallerSessionTest(TestCase):
	def test_setup_command_keeps_install_dir_last_and_uses_run_as_invoker(self):
		command = installer_waiter.setup_command('setup.exe', 'C:/temp/app')
		self.assertEqual(['setup.exe', '/S', '/CurrentUser', '/D=C:/temp/app'], command)
		self.assertEqual('C:/temp/app', command[-1].split('=', 1)[1])
		self.assertEqual('RunAsInvoker',
			installer_waiter.setup_environment({})['__COMPAT_LAYER'])

	def test_profile_preparation_writes_portable_profile_and_sentinel(self):
		with TemporaryDirectory() as temp:
			app = Path(temp) / 'app'
			app.mkdir()
			installer_session.prepare_profile(app)
			self.assertTrue((app / 'portable.txt').is_file())
			settings = json.loads((app / 'Data/Local/Settings.json').read_text())
			self.assertEqual({
				'single_instance': False, 'error_reports': False,
				'usage_metrics': False,
			}, settings)
			session = json.loads((app / 'Data/Local/Session.json').read_text())
			self.assertEqual(2, len(session['panes']))
			sentinel = app / 'Plugins/Core/fman_ui_installer_sentinel.txt'
			self.assertTrue(sentinel.is_file())

	def test_launch_refuses_unsafe_or_unavailable_setup_without_running_it(self):
		for platform, exists, key_exists in (
			('nt', True, True), ('nt', False, False), ('posix', True, False),
		):
			with self.subTest(platform=platform, exists=exists,
					key_exists=key_exists), \
				patch.object(installer_session.os, 'name', platform), \
				patch.object(installer_session.Path, 'is_file', return_value=exists), \
				patch.object(installer_session, 'registry') as registry, \
				patch('subprocess.run') as run:
				registry.key_exists.return_value = key_exists
				with self.assertRaises((OSError, RuntimeError, ValueError)):
					installer_session.launch('setup.exe')
				run.assert_not_called()

	def test_launch_starts_initial_setup_in_detached_waiter(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			setup = root / 'setup.exe'
			setup.touch()
			session_root = root / 'installer'
			session_file = session_root / 'installer.json'
			registry = FakeRegistry()
			waiter = SimpleNamespace(pid=44)
			with patch.object(installer_session.os, 'name', 'nt'), \
				patch.object(installer_session, 'SESSION_ROOT', session_root), \
				patch.object(installer_session, 'SESSION_FILE', session_file), \
				patch.object(installer_session, '_setup_path', return_value=setup), \
				patch.object(installer_session, '_registry', return_value=registry), \
				patch.object(installer_session, 'take_snapshot',
					return_value=SimpleNamespace(to_dict=lambda: {})), \
				patch.object(installer_session, 'make_fixture'), \
				patch.object(installer_waiter, 'detached_popen',
					return_value=waiter) as popen, \
				patch.object(installer_session, 'cleanup') as cleanup, \
				patch.object(installer_waiter.psutil, 'Process',
					return_value=SimpleNamespace(create_time=lambda: 123.0)), \
				patch('subprocess.run') as run:
				result = installer_session.launch(str(setup), windows=3)
			session = json.loads(session_file.read_text(encoding='utf-8'))
		self.assertEqual(44, session['waiter_pid'])
		self.assertEqual(123.0, session['waiter_create_time'])
		self.assertIsNotNone(session['setup_started_at'])
		self.assertEqual([], session['windows'])
		self.assertEqual(44, result['waiter_pid'])
		self.assertEqual(3, result['windows_requested'])
		popen.assert_called_once()
		self.assertEqual('300', popen.call_args.args[0][-1])
		cleanup.assert_not_called()
		run.assert_not_called()

	def test_state_is_safe_before_initial_setup_creates_executable(self):
		session = {
			'install_dir': 'missing-app', 'phase': 'setup',
			'setup_pid': 45, 'waiter_pid': 44, 'setup_started_at': 100.0,
		}
		with patch.object(installer_session, '_load_session', return_value=session), \
			patch.object(installer_session, '_discover_setup_pid'), \
			patch.object(installer_session, '_exit_result', return_value=None), \
			patch.object(installer_session, 'process_is_running', return_value=True), \
			patch.object(installer_session, 'dialogs_for_process', return_value=[]), \
			patch.object(installer_session, 'processes_in_app', return_value=[]), \
			patch.object(installer_session, 'read_file_version') as read_version, \
			patch.object(installer_session.time, 'time', return_value=105.0):
			result = installer_session.state()
		self.assertTrue(result['installer']['running'])
		self.assertEqual('setup', result['installer']['phase'])
		self.assertEqual(5.0, result['installer']['elapsed_seconds'])
		self.assertIsNone(result['install']['version'])
		read_version.assert_not_called()

	def test_start_requires_successful_initial_setup(self):
		session = {'install_dir': 'missing-app', 'windows_requested': 2}
		for exit_result in (None, {'exit_code': 1}):
			with self.subTest(exit_result=exit_result), \
				patch.object(installer_session, '_load_session',
					return_value=session), \
				patch.object(installer_session, '_exit_result',
					return_value=exit_result), \
				patch.object(installer_session, 'prepare_profile') as prepare:
				with self.assertRaisesRegex(RuntimeError, 'setup'):
					installer_session.start()
			prepare.assert_not_called()

	def test_start_prepares_profile_and_opens_requested_windows_after_success(self):
		sentinel = Path('sentinel')
		session = {
			'phase': 'setup', 'install_dir': 'app', 'windows_requested': 2,
			'windows': [],
		}
		windows = [{'pid': 12}, {'pid': 13}]
		with patch.object(installer_session, '_load_session', return_value=session), \
			patch.object(installer_session, '_exit_result',
				return_value={'exit_code': 0}), \
			patch.object(installer_session, 'prepare_profile',
				return_value=sentinel) as prepare, \
			patch.object(installer_session, '_start_windows',
				return_value=windows) as start_windows, \
			patch.object(installer_session, '_save_session'), \
			patch.object(installer_session, 'read_file_version',
				return_value='1.2.3'):
			result = installer_session.start()
		prepare.assert_called_once_with('app')
		start_windows.assert_called_once_with(session)
		self.assertEqual('started', session['phase'])
		self.assertEqual(windows, result['windows'])
		self.assertEqual('1.2.3', result['version'])

	def test_answer_uses_the_recorded_setup_process(self):
		session = {'setup_pid': 45, 'setup_create_time': 12.5}
		dialog = SimpleNamespace(to_dict=lambda: {})
		with patch.object(installer_session, '_load_session', return_value=session), \
			patch.object(installer_session, '_discover_setup_pid'), \
			patch.object(installer_session, 'dialogs_for_process',
				return_value=[dialog]) as dialogs, \
			patch.object(installer_session, 'click_dialog_button',
				return_value=SimpleNamespace(to_dict=lambda: {})):
			installer_session.answer('cancel')
		dialogs.assert_called_once_with(45)

	def test_cleanup_stops_tracked_setup_and_waiter_during_stall(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session = {
				'session_dir': str(root), 'install_dir': str(root / 'app'),
				'snapshot': {}, 'setup_pid': 45, 'setup_create_time': 12.5,
				'waiter_pid': 44, 'waiter_create_time': 10.5,
			}
			with patch.object(installer_session, 'SESSION_FILE',
					root / 'installer.json'), \
				patch.object(installer_session, '_load_session',
					return_value=session), \
				patch.object(installer_session, '_discover_setup_pid'), \
				patch.object(installer_session, 'kill_app_processes') as kill_apps, \
				patch.object(installer_session, 'terminate',
					return_value=True) as terminate, \
				patch.object(installer_session.UserInstallSnapshot, 'from_dict',
					return_value=object()), \
				patch.object(installer_session, 'restore_snapshot',
					return_value={'path_restored': True}):
				result = installer_session.cleanup()
		self.assertEqual([
			((45, 12.5), {}), ((44, 10.5), {}),
		], terminate.call_args_list)
		kill_apps.assert_called_once_with(session['install_dir'])
		self.assertTrue(result['cleaned'])

	def test_state_reads_waiter_exit_and_process_start_relative_to_update(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			app = root / 'app'
			app.mkdir()
			session = {
				'install_dir': str(app), 'setup_pid': 45, 'waiter_pid': 44,
				'update_started_at': 100.0, 'session_dir': str(root),
			}
			(root / 'installer_exit.json').write_text(
				json.dumps({'exit_code': 2, 'ended_at': 110.0}))
			(root / 'installer.json').write_text(json.dumps(session))
			processes = [
				SimpleNamespace(pid=1, create_time=lambda: 99.0,
					exe=lambda: str(app / 'fman.exe')),
				SimpleNamespace(pid=2, create_time=lambda: 101.0,
					exe=lambda: str(app / 'fman.exe')),
			]
			with patch.object(
					installer_session, '_load_session', return_value=session), \
				patch.object(
					installer_processes.psutil, 'process_iter',
					return_value=processes), \
				patch.object(
					installer_processes, 'window_titles',
					side_effect=[['one'], ['two']]), \
				patch.object(
					installer_session, 'read_file_version', return_value='1.2.3'), \
				patch.object(installer_session.time, 'time', return_value=111.0):
				result = installer_session.state()
			self.assertEqual(2, result['installer']['exit_code'])
			self.assertEqual([False, True], [
				p['started_after_update'] for p in result['fman_processes']])

	def test_answer_refuses_when_setup_dialog_is_not_open(self):
		session = {'setup_pid': 45}
		with patch.object(installer_session, '_load_session', return_value=session), \
			patch.object(installer_session, 'dialogs_for_process', return_value=[]):
			with self.assertRaisesRegex(RuntimeError, 'dialog'):
				installer_session.answer('retry')
