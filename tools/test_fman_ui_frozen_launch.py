"""Tests for launching isolated copies of frozen fman builds."""

import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from fixture_wait_stub import SkipFixtureWait
import frozen_launch
import launch_setup
from fixtures import CORE_SETTINGS_PATH
from parser import parser


class FrozenLaunchTest(SkipFixtureWait, TestCase):
	def _bundle(self, root):
		bundle = root / 'bundle with spaces'
		(bundle / 'Plugins' / 'Core').mkdir(parents=True)
		executable = bundle / 'fman.exe'
		executable.write_bytes(b'fman executable fixture')
		(bundle / 'Plugins' / 'Core' / 'plugin.py').write_text(
			'fixture', encoding='utf-8')
		(bundle / 'Data' / 'User').mkdir(parents=True)
		(bundle / 'Data' / 'User' / 'private.json').write_text(
			'portable profile', encoding='utf-8')
		return bundle, executable

	def test_parser_and_windows_restriction(self):
		args = parser().parse_args([
			'launch', '--frozen-exe', r'C:\build with spaces\fman.exe'])
		self.assertEqual(r'C:\build with spaces\fman.exe', args.frozen_exe)
		self.assertIsNone(parser().parse_args(['launch']).frozen_exe)
		with patch.object(launch_setup, 'frozen_platform', return_value=None):
			with self.assertRaisesRegex(ValueError, 'Windows and macOS only'):
				launch_setup.validate_launch_args(SimpleNamespace(
					large=0, deep=0, archive=0, core_settings=None,
					frozen_exe='fman.exe'))
		with patch.object(launch_setup, 'frozen_platform', return_value='windows'):
			settings = launch_setup.validate_launch_args(SimpleNamespace(
				large=0, deep=0, archive=0,
				core_settings='{"auto_update": true, "kept": 1}',
				frozen_exe='fman.exe'))[1]
		self.assertEqual({'auto_update': False, 'kept': 1}, settings)

	# Faking os.name == 'nt' on POSIX breaks pathlib, so the Windows bundle
	# checks run only on Windows; test_fman_ui_frozen_launch_mac covers macOS.
	@skipUnless(os.name == 'nt', 'Windows build folders')
	def test_copy_preserves_bundle_and_excludes_portable_data(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			bundle, executable = self._bundle(root)
			session_root = root / 'session'
			session_root.mkdir()
			original_hash = hashlib.sha256(executable.read_bytes()).hexdigest()
			with patch.object(frozen_launch.os, 'name', 'nt'), \
				patch.object(frozen_launch, 'read_file_version',
					return_value='1.2.3.4'):
				target = frozen_launch.prepare_frozen_launch(
					executable, session_root)
			self.assertEqual(bundle.resolve(), target.source_executable.parent)
			self.assertEqual(session_root / 'app' / 'fman.exe',
				target.executable)
			self.assertEqual('1.2.3.4', target.version)
			self.assertEqual(original_hash, target.sha256)
			self.assertTrue((target.executable.parent / 'Plugins' / 'Core' /
				'plugin.py').is_file())
			self.assertFalse((target.executable.parent / 'Data').exists())
			self.assertEqual('portable profile',
				(bundle / 'Data' / 'User' / 'private.json').read_text())
			self.assertEqual(original_hash,
				hashlib.sha256(executable.read_bytes()).hexdigest())

	@skipUnless(os.name == 'nt', 'Windows build folders')
	def test_rejects_missing_non_executable_and_linked_bundle_content(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			bundle, executable = self._bundle(root)
			with patch.object(frozen_launch.os, 'name', 'nt'):
				with self.assertRaisesRegex(ValueError, 'existing regular file'):
					frozen_launch.prepare_frozen_launch(
						bundle / 'missing-parent' / 'fman.exe', root / 'session')
				invalid_bundle = root / 'invalid'
				invalid_bundle.mkdir()
				invalid_executable = invalid_bundle / 'fman.exe'
				invalid_executable.mkdir()
				with self.assertRaisesRegex(ValueError, 'regular file'):
					frozen_launch.prepare_frozen_launch(
						invalid_executable, root / 'session')
				linked = bundle / 'linked.txt'
				linked.write_text('fixture', encoding='utf-8')
				with patch.object(frozen_launch, '_is_reparse_point',
						side_effect=lambda path: path == linked):
					with self.assertRaisesRegex(ValueError, 'linked or reparse'):
						frozen_launch.prepare_frozen_launch(
							executable, root / 'session')

	@skipUnless(os.name == 'nt', 'Windows build folders')
	def test_rejects_non_windows_and_copy_failure_removes_partial_copy(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			_, executable = self._bundle(root)
			session_root = root / 'session'
			session_root.mkdir()
			with patch.object(frozen_launch, 'frozen_platform', return_value=None):
				with self.assertRaisesRegex(ValueError, 'Windows and macOS only'):
					frozen_launch.prepare_frozen_launch(
						executable, session_root)
			def fail_after_partial_copy(_source, destination, **_kwargs):
				Path(destination).mkdir()
				(Path(destination) / 'partial').write_text('partial')
				raise OSError('copy failed')
			with patch.object(frozen_launch.os, 'name', 'nt'), \
				patch.object(frozen_launch.shutil, 'copytree',
					side_effect=fail_after_partial_copy):
				with self.assertRaisesRegex(OSError, 'copy failed'):
					frozen_launch.prepare_frozen_launch(
						executable, session_root)
			self.assertFalse((session_root / 'app').exists())
			self.assertTrue(executable.is_file())

	def test_frozen_environment_omits_checkout_import_path(self):
		with patch.dict(os.environ, {'PYTHONPATH': 'inherited-checkout'}):
			environment = launch_setup.fman_environment({
				'launch_kind': 'frozen', 'profile': 'private-profile',
			})
		self.assertNotIn('PYTHONPATH', environment)
		self.assertEqual('private-profile', environment['FMAN_DATA_DIRECTORY'])

	@skipUnless(os.name == 'nt', 'Windows frozen build wiring')
	def test_frozen_launch_stages_document_fixtures_in_private_profile(self) -> None:
		root = Path(self.enterContext(TemporaryDirectory())).resolve()
		bundle, executable = self._bundle(root)
		self.enterContext(patch.object(
			fman_ui, '_root', return_value=root / 'driver sessions'))
		self.enterContext(patch.object(fman_ui, 'detached_popen', autospec=True))
		start = self.enterContext(patch.object(fman_ui, '_start_fman', autospec=True))
		with patch.object(frozen_launch, 'read_file_version', return_value='1.2.3'):
			session = fman_ui._run(parser().parse_args([
				'launch', '--frozen-exe', str(executable), '--document-fixtures']))
		self.assertEqual('frozen', session['launch_kind'])
		self.assertEqual(executable.read_bytes(),
			Path(session['frozen_executable']).read_bytes())
		self.assertEqual({executable.name, 'Plugins', 'Data'},
			{item.name for item in bundle.iterdir()})
		settings = Path(session['profile']).joinpath(*CORE_SETTINGS_PATH)
		self.assertEqual({'auto_update': False}, json.loads(settings.read_bytes()))
		self.assertTrue(settings.with_name('File Type Actions.json').is_file())
		fixture = session['document_fixtures']
		self.assertTrue(Path(fixture['manifest']).is_file())
		self.assertEqual(fixture, start.call_args.args[0]['document_fixtures'])

	def test_failed_startup_cleanup_stops_process_and_removes_only_session(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			source = root / 'source-build'
			source.mkdir()
			(source / 'fman.exe').write_text('source', encoding='utf-8')
			session_root = root / 'session'
			session_root.mkdir()
			(session_root / 'profile').mkdir()
			session = {'pid': 12, 'start_time': 34}
			with patch.object(launch_setup, 'kill_process') as kill:
				self.assertIsNone(launch_setup.cleanup_failed_launch(
					session, session_root))
			kill.assert_called_once_with(12, 34)
			self.assertFalse(session_root.exists())
			self.assertEqual('source', (source / 'fman.exe').read_text())

	def test_failed_startup_cleanup_keeps_session_when_process_is_still_running(self):
		with TemporaryDirectory() as temp:
			session_root = Path(temp) / 'session'
			session_root.mkdir()
			with patch.object(launch_setup, 'kill_process',
					side_effect=RuntimeError('Could not stop process')):
				error = launch_setup.cleanup_failed_launch({
					'pid': 12, 'start_time': 34,
				}, session_root)
			self.assertIn('Could not stop process', error)
			self.assertTrue(session_root.exists())

	def test_start_fman_uses_copied_exe_and_private_environment(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			app = root / 'app'
			app.mkdir()
			executable = app / 'fman.exe'
			executable.write_bytes(b'app')
			session_root = root / 'session'
			session_root.mkdir()
			session = {
				'profile': str(root / 'profile'), 'left': str(root / 'left'),
				'right': str(root / 'right'), 'frozen_executable': str(executable),
				'launch_kind': 'frozen', 'session_id': 'session', 'port': 1,
			}
			with patch.object(fman_ui, 'fman_environment', return_value={
				'FMAN_DATA_DIRECTORY': session['profile'],
			}) as environment, \
				patch.object(fman_ui, 'detached_popen') as popen, \
				patch.object(fman_ui, 'process_start_time', return_value=2), \
				patch.object(fman_ui, 'fman_process_identity', return_value=None), \
				patch.object(fman_ui, '_wait_for_state', return_value={}), \
				patch.object(fman_ui, 'read_startup_prompts', return_value={}), \
				patch.object(fman_ui, '_api', return_value={}):
				popen.return_value.pid = 1
				fman_ui._start_fman(session, session_root)
			command = popen.call_args.args[0]
			self.assertEqual(str(executable), command[0])
			self.assertEqual([session['left'], session['right']], command[1:])
			self.assertEqual(str(app), popen.call_args.kwargs['cwd'])
			self.assertNotIn('PYTHONPATH', popen.call_args.kwargs['env'])
			environment.assert_called_once_with(session)


if __name__ == '__main__':
	from unittest import main
	main()
