"""Tests for launch setup and arguments in the fman UI driver."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import ANY, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from launch_cleanup import LaunchCleanupPolicy, StaleSweepResult
from launch_case import LaunchCase


class FmanUiLaunchTest(LaunchCase):
	def test_launch_publishes_current_session_before_fman_startup(self):
		with TemporaryDirectory() as temp, \
			patch.dict(os.environ, {'TEMP': temp}):
			root = Path(temp) / 'fman-ui'
			current = root / 'current.json'
			def start_fman(session, session_root):
				self.assertEqual(session['session_id'], json.loads(
					current.read_text(encoding='utf-8'))['session_id'])
				self.assertTrue((session_root / fman_ui.SESSION_FILE).is_file())
				return {'ok': True}
			with patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
				patch.object(fman_ui, '_reserve_port', return_value=45678), \
				patch.object(fman_ui, '_start_fman', side_effect=start_fman), \
				patch.object(fman_ui, 'detached_popen'):
				session = fman_ui._launch(fman_ui._parser().parse_args(['launch']))
			self.assertEqual(session,
				json.loads(current.read_text(encoding='utf-8')))

	def test_launch_creates_isolated_profile_and_fixture_layout(self):
		with TemporaryDirectory() as temp, patch.dict(os.environ, {'TEMP': temp}):
			with patch.object(fman_ui, '_reserve_port', return_value=45678), \
				patch.object(fman_ui, '_wait_for_state', return_value={'ok': True}), \
				patch.object(fman_ui, 'process_start_time', return_value=10.5), \
				patch.object(fman_ui, 'fman_process_identity',
					return_value=(456, 20)), \
				patch.object(fman_ui, 'reap_stale',
					return_value=StaleSweepResult()) as reap_stale, \
				patch.object(fman_ui.subprocess, 'Popen') as popen, \
				patch.object(fman_ui.subprocess, 'run'), \
				patch.object(fman_ui, '_api', return_value={
					'width': 1280, 'height': 800,
					'available_width': 1920, 'available_height': 1080,
				}) as api, \
				patch.object(fman_ui, 'read_startup_prompts', return_value={
					'demo_mode': False, 'update_check_scheduled': True,
					'dialog': None,
				}):
				popen.return_value.pid = 123
				session = fman_ui._launch(SimpleNamespace(
					left=None, right=None, large=0, deep=0, archive=0,
					core_settings=None,
					previous_version=None))
				settings = json.loads(
					(Path(session['profile']) / 'Local' / 'Settings.json').read_text())
				self.assertFalse(settings['error_reports'])
				self.assertFalse(settings['usage_metrics'])
				self.assertTrue(settings['scripting_api']['automation'])
				self.assertEqual(45678, settings['scripting_api']['port'])
				self.assertEqual(
					{'width': 1280, 'height': 800},
					{key: session['window'][key] for key in ('width', 'height')})
				session_settings = json.loads(
					(Path(session['profile']) / 'Local' / 'Session.json').read_text())
				self.assertEqual([{}, {}], session_settings['panes'])
				self.assertNotIn('fman_version', session_settings)
				self.assertNotIn('network_share', session)
				self.assertNotIn('network_share_unc', session)
				self.assertTrue((Path(session['left']) / 'visible.txt').exists())
				self.assertTrue((Path(session['left']) / 'hidden.txt').exists())
				self.assertTrue((Path(session['left']) / 'folder').is_dir())
				self.assertTrue((Path(session['left']) / '[--brackets--]' /
					'visible.txt').exists())
				self.assertTrue((Path(session['left']) / 'ages' /
					'age_400d_old.txt').exists())
				video = Path(session['left']) / 'video.mp4'
				self.assertEqual(
					(Path(fman_ui.__file__).resolve().parents[2] /
						'examples' / 'left_pane' / 'dummy.mp4').stat().st_size,
					video.stat().st_size)
				self.assertFalse((Path(session['right']) / 'video.mp4').exists())
				version_path = (Path(fman_ui.__file__).resolve().parents[2] /
					'src' / 'build' / 'settings' / 'base.json')
				build_settings = json.loads(
					version_path.read_text(encoding='utf-8'))
				self.assertEqual(
					build_settings['version'], session['build']['version'])
				self.assertIn('commit', session['build'])
				self.assertIn('dirty', session['build'])
				self.assertIn('checkout_path', session['build'])
				self.assertIn('python', session['build'])
				if os.name == 'nt':
					fman_ui.subprocess.run.assert_any_call(
						['attrib', '+h', str(Path(session['left']) / 'hidden.txt')],
						check=True, stdout=fman_ui.subprocess.DEVNULL,
						stderr=fman_ui.subprocess.DEVNULL)
				self.assertEqual(session, fman_ui._read_current())
				reap_stale.assert_called_once_with(
					fman_ui._root(), ANY, launch_policy=LaunchCleanupPolicy())
				session_data = json.loads((Path(session['profile']).parent /
					'session.json').read_text())
				self.assertEqual(session['build'], session_data['build'])
				self.assertEqual(123, session_data['pid'])
				self.assertEqual([
					call(session, 'POST', '/v1/window', {
						'width': 1280, 'height': 800,
					})], api.call_args_list)
				self.assertEqual(10.5, session_data['start_time'])
				self.assertEqual(456, session_data['fman_pid'])
				self.assertEqual(20, session_data['fman_start_time'])
				self.assertIn(
					'session_reaper.py', popen.call_args_list[1].args[0][1])

	def test_first_start_leaves_consent_unanswered_and_session_unseeded(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp, first_start=True)
			local = Path(session['profile']) / 'Local'
			settings = json.loads((local / 'Settings.json').read_text())
			self.assertNotIn('error_reports', settings)
			self.assertNotIn('usage_metrics', settings)
			self.assertTrue(settings['scripting_api']['automation'])
			self.assertFalse((local / 'Session.json').exists())

	def test_launch_with_caller_left_does_not_create_deep_fixture(self):
		with TemporaryDirectory() as temp:
			left = Path(temp) / 'provided-left'
			left.mkdir()
			session = self._launch(temp, deep=2, left=str(left))
			self.assertNotIn('deep', session)
			self.assertFalse((left / 'deep').exists())

		with TemporaryDirectory() as temp, \
			patch.object(fman_ui, 'detached_popen',
				wraps=fman_ui.detached_popen) as detached:
			session = self._launch(temp, previous_version='1.0.0')
			settings = json.loads((Path(session['profile']) / 'Local' /
				'Session.json').read_text(encoding='utf-8'))
		self.assertEqual('1.0.0', settings['fman_version'])
		self.assertEqual(2, detached.call_count)

	def test_start_fman_resizes_after_state_is_reachable(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			root.mkdir()
			session = {
				'profile': str(root / 'profile'), 'left': str(root / 'left'),
				'right': str(root / 'right'), 'port': 123,
			}
			state = {'ok': True}
			with patch.object(fman_ui.subprocess, 'Popen') as popen, \
				patch.object(fman_ui, 'process_start_time', return_value=3.0), \
				patch.object(fman_ui, 'fman_process_identity', return_value=None), \
				patch.object(fman_ui, '_wait_for_state', return_value=state), \
				patch.object(fman_ui, 'read_startup_prompts', return_value={
					'demo_mode': False, 'update_check_scheduled': True,
					'dialog': None,
				}), \
				patch.object(fman_ui, '_api', return_value={
					'width': 1280, 'height': 768,
					'available_width': 1920, 'available_height': 1080,
				}) as api:
				popen.return_value.pid = 21
				result = fman_ui._start_fman(session, root)
		self.assertEqual((1280, 768), (
			result['window']['width'], result['window']['height']))
		api.assert_called_once_with(session, 'POST', '/v1/window', {
			'width': 1280, 'height': 800})

	def test_start_fman_passes_demo_argument_when_session_has_demo(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			root.mkdir()
			session = {
				'profile': str(root / 'profile'), 'left': str(root / 'left'),
				'right': str(root / 'right'), 'port': 123, 'demo': 1,
			}
			with patch.object(fman_ui, 'detached_popen') as popen, \
				patch.object(fman_ui, 'process_start_time', return_value=3.0), \
				patch.object(fman_ui, 'fman_process_identity', return_value=None), \
				patch.object(fman_ui, '_wait_for_state', return_value={}), \
				patch.object(fman_ui, 'read_startup_prompts',
					return_value={'demo_mode': True, 'update_check_scheduled': False,
						'dialog': None}, create=True), \
				patch.object(fman_ui, '_api', return_value={
					'width': 1280, 'height': 768,
					'available_width': 1920, 'available_height': 1080,
				}):
				popen.return_value.pid = 21
				result = fman_ui._start_fman(session, root)
		self.assertEqual(['--automation-demo', '1'],
			popen.call_args.args[0][-2:])
		self.assertTrue(result['startup_prompts']['demo_mode'])
		self.assertEqual(result['startup_prompts'], session['startup_prompts'])

	def test_start_fman_does_not_pass_demo_argument_without_session_demo(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			root.mkdir()
			session = {
				'profile': str(root / 'profile'), 'left': str(root / 'left'),
				'right': str(root / 'right'), 'port': 123,
			}
			with patch.object(fman_ui, 'detached_popen') as popen, \
				patch.object(fman_ui, 'process_start_time', return_value=3.0), \
				patch.object(fman_ui, 'fman_process_identity', return_value=None), \
				patch.object(fman_ui, '_wait_for_state', return_value={}), \
				patch.object(fman_ui, 'read_startup_prompts',
					return_value={'demo_mode': False,
						'update_check_scheduled': True, 'dialog': None}, create=True), \
				patch.object(fman_ui, '_api', return_value={
					'width': 1280, 'height': 768,
					'available_width': 1920, 'available_height': 1080,
				}):
				popen.return_value.pid = 21
				fman_ui._start_fman(session, root)
		self.assertNotIn('--automation-demo', popen.call_args.args[0])

	def test_demo_launch_leaves_consent_unanswered_and_saves_demo_id(self):
		with TemporaryDirectory() as temp, \
			patch.object(fman_ui, 'read_startup_prompts', return_value={
				'demo_mode': True, 'update_check_scheduled': False, 'dialog': None,
			}, create=True):
			session = self._launch(temp, demo=1)
			settings = json.loads((Path(session['profile']) / 'Local' /
				'Settings.json').read_text(encoding='utf-8'))
			self.assertNotIn('error_reports', settings)
			self.assertNotIn('usage_metrics', settings)
			self.assertEqual(1, session['demo'])
			self.assertTrue((Path(session['profile']) / 'Local' /
				'Session.json').exists())
			self.assertIn('startup_prompts', session)

	def test_invalid_launch_options_fail_before_session_directory_is_created(self):
		with TemporaryDirectory() as temp, patch.dict(os.environ, {'TEMP': temp}):
			for args in (
				SimpleNamespace(left=None, right=None, large=-1, deep=0, archive=0,
					core_settings=None),
				SimpleNamespace(left=None, right=None, large=0, deep=0, archive=0,
					core_settings='[1]'),
				SimpleNamespace(left=None, right=None, large=0, deep=-1, archive=0,
					core_settings=None, previous_version=None),
				SimpleNamespace(left=None, right=None, large=0, deep=5001, archive=0,
					core_settings=None, previous_version=None),
				SimpleNamespace(left=None, right=None, large=0, deep=0, archive=0,
					core_settings=None, previous_version=' '),
				SimpleNamespace(left=None, right=None, large=0, deep=0, archive=0,
					core_settings=None, previous_version=''),
				SimpleNamespace(left=None, right=None, large=0, deep=0, archive=0,
					core_settings=None, previous_version='1.0.0',
					first_start=True),
				SimpleNamespace(left=temp, right=None, large=0, deep=0, archive=0,
					core_settings=None, shortcuts=True),
				SimpleNamespace(left=None, right=None, large=0, deep=0, archive=0,
					core_settings=None, shortcuts=True, mapped_drive=True),
				SimpleNamespace(left=None, right=None, large=0, large_text=True,
					deep=0, archive=0, core_settings=None),
				SimpleNamespace(left=temp, right=None, large=1, large_text=True,
					deep=0, archive=0, core_settings=None),
				SimpleNamespace(left=None, right=None, large=250001,
					large_text=False, deep=0, archive=0, core_settings=None),
			):
				with self.subTest(args=args), self.assertRaises(ValueError):
					fman_ui._launch(args)
				self.assertFalse((Path(temp) / 'fman-ui').exists())

	def test_plugin_info_fixtures_reach_the_isolated_fman_process(self):
		with TemporaryDirectory() as temp:
			session = {
				'profile': str(Path(temp) / 'profile'),
				'left': str(Path(temp) / 'left'),
				'right': str(Path(temp) / 'right'),
				'plugin_info_fixtures': True,
			}
			with patch.object(fman_ui, 'detached_popen') as popen, \
				patch.object(fman_ui, '_wait_for_state', return_value={}), \
				patch.object(fman_ui, 'read_startup_prompts', return_value={}), \
				patch.object(fman_ui, 'wait_for_fixtures',
					side_effect=lambda session, state, *args: state), \
				patch.object(fman_ui, '_api', return_value={}), \
				patch.object(fman_ui, 'process_start_time', return_value=1), \
				patch.object(fman_ui, 'fman_process_identity', return_value=None):
				popen.return_value.pid = 123
				fman_ui._start_fman(session, Path(temp))
			environment = popen.call_args.kwargs['env']
			catalog = json.loads(environment['FMAN_UI_PLUGIN_INFO_CATALOG'])
			self.assertEqual(
				{'FmanShortReadmeFixture', 'FmanLongReadmeFixture'},
				{entry['name'] for entry in catalog})
