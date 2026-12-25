"""Tests for launch setup and arguments in the fman UI driver."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import ANY, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from fixture_wait_stub import SkipFixtureWait
from fixtures import FAVORITES_PLUGIN_PACKAGE
import session_reaper


class FmanUiLaunchTest(SkipFixtureWait, TestCase):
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
				patch.object(fman_ui, 'reap_stale'), \
				patch.object(fman_ui, '_reserve_port', return_value=45678), \
				patch.object(fman_ui, '_start_fman', side_effect=start_fman), \
				patch.object(fman_ui, 'detached_popen'):
				session = fman_ui._launch(fman_ui._parser().parse_args(['launch']))
			self.assertEqual(session,
				json.loads(current.read_text(encoding='utf-8')))

	def test_launch_creates_archive_fixture_and_reports_its_path(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp, archive=3)
			archive = Path(session['left']) / 'archive.zip'
			self.assertEqual(str(archive), session['archive'])
			self.assertTrue(archive.is_file())

	def test_launch_forwards_large_file_option_to_archive_fixture(self):
		with TemporaryDirectory() as temp, \
			patch.object(
				fman_ui, 'make_archive_fixture', return_value=Path('archive.zip')
			) as make_archive:
			session = self._launch(temp, archive=3, archive_large_file=True)
		make_archive.assert_called_once_with(
			Path(session['left']), 3, include_large_file=True)

	def test_launch_with_caller_left_does_not_create_archive_fixture(self):
		with TemporaryDirectory() as temp:
			left = Path(temp) / 'provided-left'
			left.mkdir()
			session = self._launch(temp, archive=3, left=str(left))
			self.assertNotIn('archive', session)
			self.assertFalse((left / 'archive.zip').exists())

	def test_launch_installs_platform_test_plugin_only_when_requested(self):
		with TemporaryDirectory() as temp, \
			patch('launch_extras.install_platform_test_plugin') as install:
			session = self._launch(temp, platform_test_plugin=True)
			install.assert_called_once_with(
				Path(session['profile']),
				Path(fman_ui.__file__).resolve().parents[2],
			)
			self.assertTrue(session['platform_test_plugin'])

		with TemporaryDirectory() as temp, \
			patch('launch_extras.install_platform_test_plugin') as install:
			session = self._launch(temp)
			install.assert_not_called()
			self.assertNotIn('platform_test_plugin', session)

	def test_launch_saves_favorites_fixture_directory_before_startup(self):
		with TemporaryDirectory() as temp:
			def start_fman(session, _session_root):
				plugin_dir = Path(session['favorites_plugin_dir'])
				self.assertTrue((plugin_dir / FAVORITES_PLUGIN_PACKAGE /
					'__init__.py').is_file())
				self.assertEqual(str(plugin_dir), session['favorites_plugin_dir'])
			with patch.object(fman_ui, '_start_fman', side_effect=start_fman):
				session = self._launch(temp, favorites_plugin=True)
			stored = json.loads((Path(session['profile']).parent /
				'session.json').read_text(encoding='utf-8'))
			self.assertEqual(session['favorites_plugin_dir'],
				stored['favorites_plugin_dir'])
			self.assertEqual('FMAN-Favorites',
				Path(session['favorites_plugin_dir']).name)

	def test_launch_does_not_install_favorites_fixture_by_default(self):
		with TemporaryDirectory() as temp, \
			patch('launch_extras.install_favorites_plugin') as install:
			session = self._launch(temp)
		install.assert_not_called()
		self.assertNotIn('favorites_plugin_dir', session)

	def test_favorites_fixture_uses_a_separate_directory_per_session(self):
		with TemporaryDirectory() as temp:
			first = self._launch(temp, favorites_plugin=True)
			second = self._launch(temp, favorites_plugin=True)
			self.assertNotEqual(first['favorites_plugin_dir'],
				second['favorites_plugin_dir'])
			self.assertTrue(Path(first['favorites_plugin_dir']).is_dir())
			self.assertTrue(Path(second['favorites_plugin_dir']).is_dir())

	def test_failed_favorites_plugin_startup_removes_session_fixture(self):
		with TemporaryDirectory() as temp:
			unrelated = Path(temp) / 'unrelated-profile'
			unrelated.mkdir()
			sentinel = unrelated / 'keep.txt'
			sentinel.write_text('keep', encoding='utf-8')
			template = (Path(fman_ui.__file__).resolve().parents[2] /
				'tools' / 'fman_ui' / 'favorites_test_plugin' /
				'FMAN-Favorites')
			def fail_start(session, _session_root):
				self.assertTrue(Path(session['favorites_plugin_dir']).is_dir())
				raise RuntimeError('startup failed')
			with patch.object(fman_ui, '_start_fman', side_effect=fail_start):
				with self.assertRaisesRegex(RuntimeError, 'startup failed'):
					self._launch(temp, favorites_plugin=True)
			self.assertEqual([], list((Path(temp) / 'fman-ui').glob('*/')))
			self.assertEqual('keep', sentinel.read_text(encoding='utf-8'))
			self.assertTrue((template / 'README.md').is_file())

	def test_close_removes_favorites_fixture_but_leaves_unrelated_files(self):
		with TemporaryDirectory() as temp:
			unrelated = Path(temp) / 'unrelated.txt'
			unrelated.write_text('keep', encoding='utf-8')
			session = self._launch(temp, favorites_plugin=True)
			plugin_dir = Path(session['favorites_plugin_dir'])
			self.assertTrue(plugin_dir.is_dir())
			with patch.object(fman_ui, '_root', return_value=Path(temp) / 'fman-ui'), \
				patch.object(fman_ui, '_clear_current'), \
				patch.object(session_reaper, 'cleanup_session', return_value=0):
				fman_ui._run(SimpleNamespace(action='close'))
			self.assertFalse(plugin_dir.exists())
			self.assertEqual('keep', unrelated.read_text(encoding='utf-8'))

	def _launch(self, temp, *, large=0, large_text=False, deep=0, archive=0,
			archive_large_file=False,
			core_settings=None, left=None, right=None,
			previous_version=None, first_start=False, demo=None,
		network_share=False, platform_test_plugin=False, shortcuts=False,
		favorites_plugin=False):
		patches = (
			patch.dict(os.environ, {'TEMP': temp}),
			patch.object(fman_ui, '_reserve_port', return_value=45678),
			patch.object(fman_ui, '_root', return_value=Path(temp) / 'fman-ui'),
			patch.object(fman_ui, '_wait_for_state', return_value={'ok': True}),
			patch.object(fman_ui, 'process_start_time', return_value=10.5),
			patch.object(fman_ui, 'fman_process_identity',
				return_value=(456, 20)),
			patch.object(fman_ui, 'reap_stale'),
			patch.object(fman_ui.subprocess, 'Popen'),
			patch.object(fman_ui.subprocess, 'run'),
			patch.object(fman_ui, '_api', return_value={
				'width': 1280, 'height': 800,
				'available_width': 1920, 'available_height': 1080,
			}),
			patch.object(fman_ui, 'read_startup_prompts', return_value={
				'demo_mode': False, 'update_check_scheduled': True,
				'dialog': None,
			}),
		)
		with patches[0], patches[1], patches[2], patches[3], patches[4], \
			patches[5], patches[6], patches[7] as popen, patches[8], \
			patches[9] as api, patches[10]:
			popen.return_value.pid = 123
			session = fman_ui._launch(SimpleNamespace(
				left=left, right=right, large=large, large_text=large_text,
				deep=deep, archive=archive, archive_large_file=archive_large_file,
				core_settings=core_settings,
				previous_version=previous_version, first_start=first_start,
				demo=demo, network_share=network_share,
				platform_test_plugin=platform_test_plugin, shortcuts=shortcuts,
				favorites_plugin=favorites_plugin))
			self.popen_calls = popen.call_args_list
			self.api_calls = api.call_args_list
			return session

	def test_launch_creates_isolated_profile_and_fixture_layout(self):
		with TemporaryDirectory() as temp, patch.dict(os.environ, {'TEMP': temp}):
			with patch.object(fman_ui, '_reserve_port', return_value=45678), \
				patch.object(fman_ui, '_wait_for_state', return_value={'ok': True}), \
				patch.object(fman_ui, 'process_start_time', return_value=10.5), \
				patch.object(fman_ui, 'fman_process_identity',
					return_value=(456, 20)), \
				patch.object(fman_ui, 'reap_stale') as reap_stale, \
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
				reap_stale.assert_called_once()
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

	def test_launch_creates_large_left_fixture_and_core_settings(self):
		with TemporaryDirectory() as temp:
			session = self._launch(
				temp, large=3, core_settings='{"file_age_style": "tint"}')
			self.assertIn(
				call(session, 'POST', '/v1/window', {'width': 1280, 'height': 800}),
				self.api_calls)
			self.assertEqual(1, len(self.api_calls))
			self.assertEqual(3, len(list((Path(session['left']) / 'large').iterdir())))
			self.assertFalse((Path(session['right']) / 'large').exists())
			settings_path = (Path(session['profile']) / 'Plugins' / 'User' /
				'Settings' / 'Core Settings.json')
			self.assertEqual({'file_age_style': 'tint'},
				json.loads(settings_path.read_text(encoding='utf-8')))

	def test_launch_creates_text_only_in_generated_left_fixture(self):
		with TemporaryDirectory() as temp:
			provided_right = Path(temp) / 'provided-right'
			provided_right.mkdir()
			sentinel = provided_right / 'keep.txt'
			sentinel.write_text('keep', encoding='utf-8')
			session = self._launch(temp, large=2, large_text=True,
				right=str(provided_right))
			files = sorted((Path(session['left']) / 'large').iterdir())
			self.assertIn('needle', files[0].read_text(encoding='utf-8'))
			self.assertNotIn('needle', files[1].read_text(encoding='utf-8'))
			self.assertEqual('keep', sentinel.read_text(encoding='utf-8'))
			self.assertFalse((provided_right / 'large').exists())

	def test_high_count_text_option_is_forwarded_to_generator(self):
		with TemporaryDirectory() as temp, \
			patch.object(fman_ui, 'make_large_folder') as make_large:
			self._launch(temp, large=250000, large_text=True)
		make_large.assert_called_once_with(ANY, 250000, ANY, text=True)

	def test_launch_creates_deep_left_fixture_and_reports_level_six(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp, deep=2)
			deep = Path(session['left']) / 'deep' / 'level_1' / 'level_2' / \
				'level_3' / 'level_4' / 'level_5' / 'level_6'
			self.assertEqual(str(deep), session['deep'])
			self.assertTrue(deep.is_dir())

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_launch_creates_and_reports_network_share_when_requested(self):
		with TemporaryDirectory() as temp, \
			patch('network_share.Path.is_dir', return_value=True):
			session = self._launch(temp, network_share=True)
			self.assertTrue(session['network_share'].startswith(
				'network://localhost/D$/'))
			self.assertTrue(session['network_share'].endswith('/share'))
			self.assertTrue(session['network_share_unc'].endswith('\\share'))
			self.assertTrue((Path(session['profile']).parent / 'share' /
				'visible.txt').is_file())

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_launch_creates_shortcut_fixtures_before_fman_starts(self):
		order = []
		fixtures = SimpleNamespace(to_dict=lambda: {
			'local': 'l.lnk', 'offline': 'o.lnk', 'offline_target': r'\\x\y',
		})
		def make(left):
			order.append(('shortcuts', left))
			return fixtures
		with TemporaryDirectory() as temp, \
			patch.object(fman_ui.os, 'name', 'nt'), \
			patch('launch_extras.make_shortcut_fixtures', side_effect=make), \
			patch.object(fman_ui, '_start_fman',
				side_effect=lambda *_args: order.append(('start', None))):
			session = self._launch(temp, shortcuts=True)
		self.assertEqual(
			[('shortcuts', Path(session['left'])), ('start', None)], order)
		self.assertEqual(fixtures.to_dict(), session['shortcuts'])

	def test_launch_rejects_shortcuts_outside_windows(self):
		with TemporaryDirectory() as temp, patch.dict(os.environ, {'TEMP': temp}):
			# Restore os.name before Path() runs again: it picks the class from it.
			with patch.object(fman_ui.os, 'name', 'posix'), \
				self.assertRaisesRegex(ValueError, 'Windows only'):
				fman_ui._launch(SimpleNamespace(left=None, right=None, large=0,
					deep=0, archive=0, core_settings=None, shortcuts=True))
			self.assertFalse((Path(temp) / 'fman-ui').exists())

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
