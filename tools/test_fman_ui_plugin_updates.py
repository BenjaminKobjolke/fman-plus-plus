"""Tests for session-scoped plugin update fixtures in the UI driver."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from fixture_wait_stub import SkipFixtureWait
from parser import parser
from plugin_update_fixtures import (
	advance_plugin_update_release, seed_plugin_update_fixtures,
)


class PluginUpdateFixturesTest(SkipFixtureWait, TestCase):
	def _launch(self, temp: str, enabled: bool = True) -> dict:
		arguments = ['launch']
		if enabled:
			arguments.append('--plugin-update-fixtures')
		with patch.dict(os.environ, {'TEMP': temp}), \
			patch.object(fman_ui, '_reserve_port', return_value=45678), \
			patch.object(fman_ui, '_wait_for_state', return_value={'ok': True}), \
			patch.object(fman_ui, 'process_start_time', return_value=10.5), \
			patch.object(fman_ui, 'fman_process_identity',
				return_value=(456, 20)), \
			patch.object(fman_ui, 'reap_stale'), \
			patch.object(fman_ui.subprocess, 'Popen') as popen, \
			patch.object(fman_ui.subprocess, 'run'), \
			patch.object(fman_ui, '_api', return_value={
				'width': 1280, 'height': 800,
				'available_width': 1920, 'available_height': 1080,
			}), \
			patch.object(fman_ui, 'read_startup_prompts', return_value={
				'demo_mode': False, 'update_check_scheduled': True,
				'dialog': None,
			}):
			popen.return_value.pid = 123
			return fman_ui._launch(parser().parse_args(arguments))

	def test_seeding_creates_catalog_installs_manifest_and_release_archives(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp) / 'profile'
			manifest = seed_plugin_update_fixtures(profile)
			data = json.loads(manifest.read_text(encoding='utf-8'))
			self.assertEqual({'FmanOutdatedPluginFixture',
				'FmanCurrentPluginFixture'},
				{entry['name'] for entry in data['plugins']})
			for entry in data['plugins']:
				plugin_dir = profile / 'Plugins' / 'Third-party' / entry['name']
				metadata = json.loads((plugin_dir / 'Plugin.json').read_text(
					encoding='utf-8'))
				self.assertEqual('catalog', metadata['source'])
				self.assertEqual(entry['installed_version'], metadata['ref'])
				self.assertTrue((plugin_dir / '__init__.py').is_file())
				for release in entry['releases']:
					archive = manifest.parent / release['archive']
					self.assertTrue(archive.is_file())
					with zipfile.ZipFile(archive) as zip_file:
						metadata = json.loads(zip_file.read(
							entry['name'] + '/Plugin.json'))
						self.assertEqual(release['version'], metadata['ref'])
						self.assertIn(entry['name'] + '/__init__.py',
							zip_file.namelist())

	def test_launch_flag_seeds_and_reports_session_fixture_expectations(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp)
			self.assertEqual(2, len(session['plugin_update_fixtures']))
			self.assertEqual({
				('FmanOutdatedPluginFixture', 'v1.0.0', 'v2.0.0'),
				('FmanCurrentPluginFixture', 'v2.0.0', 'v2.0.0'),
			}, {(fixture['name'], fixture['installed_version'],
				fixture['latest_version'])
				for fixture in session['plugin_update_fixtures']})
			self.assertTrue(Path(session['plugin_update_fixture_manifest']).is_file())
			self.assertFalse((Path(session['profile']) / 'Plugins' / 'User' /
				'Settings' / 'Core Settings.json').exists())
			stored = json.loads((Path(session['profile']).parent /
				'session.json').read_text(encoding='utf-8'))
			self.assertEqual(list(session['plugin_update_fixtures']),
				stored['plugin_update_fixtures'])
			self.assertEqual(session['plugin_update_fixture_manifest'],
				stored['plugin_update_fixture_manifest'])

	def test_launch_flag_defaults_off(self):
		self.assertFalse(parser().parse_args(['launch']).plugin_update_fixtures)
		with TemporaryDirectory() as temp:
			session = self._launch(temp, enabled=False)
			self.assertNotIn('plugin_update_fixtures', session)
			self.assertFalse((Path(session['profile']) / 'Local' /
				'PluginUpdateFixtures').exists())

	def test_restart_reuses_saved_fixture_session_without_reseeding(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp)
			manifest = Path(session['plugin_update_fixture_manifest'])
			before = manifest.read_bytes()
			seen = []
			def restart(saved, _api, start_fman, _current_path):
				seen.append(saved)
				self.assertEqual(str(manifest),
					saved['plugin_update_fixture_manifest'])
				return {'ok': True}
			with patch.object(fman_ui, '_read_current', return_value=session), \
				patch.object(fman_ui, 'restart_session', side_effect=restart):
				fman_ui._run(SimpleNamespace(action='restart',
					restore_panes=False, session=None))
			self.assertEqual([session], seen)
			self.assertEqual(before, manifest.read_bytes())

	def test_launch_and_restart_return_update_prompt_for_followup_dialog_read(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp)
			session_root = Path(session['profile']).parent
			prompt = {
				'type': 'MessageBox', 'title': 'Plugin updates',
				'text': 'FmanOutdatedPluginFixture: installed v1.0.0 · '
					'latest v2.0.0 · update available',
				'buttons': ['Yes', 'No'], 'items': [], 'current_index': -1,
			}
			def api(_session, _method, path, _payload=None):
				if path == '/v1/state':
					return {'startup': {'window_shown': True}}
				if path == '/v1/dialog':
					return {'dialog': prompt}
				return {'width': 1280, 'height': 800}
			with patch.object(fman_ui, 'detached_popen') as start, \
				patch.object(fman_ui, 'process_start_time', return_value=10.5), \
				patch.object(fman_ui, 'fman_process_identity',
					return_value=(456, 20)), patch.object(
					fman_ui, '_wait_for_state', return_value={'ok': True}), \
				patch.object(fman_ui, '_api', side_effect=api), \
				patch.object(fman_ui, 'read_startup_prompts',
					wraps=fman_ui.read_startup_prompts) as read_prompts:
				start.return_value.pid = 123
				launched = fman_ui._start_fman(session, session_root)
				self.assertEqual(prompt, launched['startup_prompts']['dialog'])
				self.assertEqual(prompt, session['startup_prompts']['dialog'])
				read_prompts.assert_called_once()
				def restart(saved, _api, start_fman, _current_path):
					return start_fman(saved, session_root)
				with patch.object(fman_ui, '_read_current', return_value=session), \
					patch.object(fman_ui, '_current_path',
						return_value=Path(temp) / 'current.json'), \
					patch.object(fman_ui, 'restart_session',
						side_effect=restart):
					restarted = fman_ui._run(SimpleNamespace(
						action='restart', restore_panes=False, session=None))
				self.assertEqual(prompt,
					restarted['startup_prompts']['dialog'])
				with patch.object(fman_ui, '_read_current', return_value=session), \
					patch.object(fman_ui, '_api', return_value={
						'dialog': prompt}):
					readout = fman_ui._run(parser().parse_args([
						'dialog', '--session', session['session_id']]))
				self.assertEqual(prompt, readout['dialog'])

	def test_child_environment_enables_fixture_mode_on_launch_and_restart(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp)
			with patch.dict(os.environ, {
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': 'inherited',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': 'inherited.json',
			}):
				# Exercise the real child environment without starting fman.
				from unittest.mock import mock_open
				with patch.object(Path, 'open', mock_open()), \
					patch.object(fman_ui, 'detached_popen') as start, \
					patch.object(fman_ui, 'process_start_time', return_value=1.0), \
					patch.object(fman_ui, 'fman_process_identity',
						return_value=(123, 1.0)), \
					patch.object(fman_ui, '_wait_for_state',
						return_value={'ok': True}), \
					patch.object(fman_ui, '_api', return_value={}), \
					patch.object(fman_ui, 'read_startup_prompts', return_value={
						'demo_mode': False, 'update_check_scheduled': True,
						'dialog': None,
					}):
					start.return_value.pid = 123
					fman_ui._start_fman(session, Path(temp) / 'session')
					child_env = start.call_args.kwargs['env']
				self.assertEqual('1', child_env['FMAN_UI_PLUGIN_UPDATE_FIXTURES'])
				self.assertEqual(session['plugin_update_fixture_manifest'],
					child_env['FMAN_UI_PLUGIN_UPDATE_MANIFEST'])

	def test_ordinary_child_environment_clears_inherited_fixture_controls(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp, enabled=False)
			with patch.dict(os.environ, {
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': 'stale.json',
			}), patch.object(Path, 'open') as open_file, \
				patch.object(fman_ui, 'detached_popen') as start, \
				patch.object(fman_ui, 'process_start_time', return_value=1.0), \
				patch.object(fman_ui, 'fman_process_identity',
					return_value=(123, 1.0)), \
				patch.object(fman_ui, '_wait_for_state',
					return_value={'ok': True}), \
				patch.object(fman_ui, '_api', return_value={}), \
				patch.object(fman_ui, 'read_startup_prompts', return_value={
					'demo_mode': False, 'update_check_scheduled': True,
					'dialog': None,
				}):
				open_file.return_value.__enter__.return_value = Mock()
				start.return_value.pid = 123
				fman_ui._start_fman(session, Path(temp) / 'session')
				child_env = start.call_args.kwargs['env']
				self.assertNotIn('FMAN_UI_PLUGIN_UPDATE_FIXTURES', child_env)
				self.assertNotIn('FMAN_UI_PLUGIN_UPDATE_MANIFEST', child_env)

	def test_failed_launch_removes_seeded_plugins_and_archives(self):
		with TemporaryDirectory() as temp:
			manifest_paths = []
			def fail_start(session, _session_root):
				manifest_paths.append(Path(
					session['plugin_update_fixture_manifest']))
				raise RuntimeError('startup failed')
			with patch.object(fman_ui, '_start_fman', side_effect=fail_start), \
				self.assertRaisesRegex(RuntimeError, 'startup failed'):
				self._launch(temp)
			self.assertEqual(1, len(manifest_paths))
			self.assertFalse(manifest_paths[0].parent.parent.exists())

	def test_release_switch_changes_only_the_selected_fixture_session(self):
		with TemporaryDirectory() as temp:
			first = self._launch(str(Path(temp) / 'one'))
			second = self._launch(str(Path(temp) / 'two'))
			first_manifest = Path(first['plugin_update_fixture_manifest'])
			second_manifest = Path(second['plugin_update_fixture_manifest'])
			first_before = json.loads(first_manifest.read_text(encoding='utf-8'))
			second_before = second_manifest.read_bytes()
			args = parser().parse_args([
				'plugin-update-release', 'v3.0.0', '--session', first['session_id']])
			with patch.object(fman_ui, '_read_current', return_value=first):
				result = fman_ui._run(args)
			self.assertEqual('v3.0.0', result['latest_version'])
			self.assertEqual(first['session_id'], result['session_id'])
			changed = json.loads(first_manifest.read_text(encoding='utf-8'))
			self.assertEqual(second_before, second_manifest.read_bytes())
			self.assertEqual(first_before['plugins'][1], changed['plugins'][1])
			self.assertEqual(first_before['plugins'][0]['installed_version'],
				changed['plugins'][0]['installed_version'])
			self.assertEqual('v3.0.0', changed['plugins'][0]['latest_version'])
			self.assertEqual(first['session_id'], result['session_id'])
			restart_args = parser().parse_args([
				'restart', '--session', first['session_id']])
			with patch.object(fman_ui, '_read_current', return_value=first), \
				patch.object(fman_ui, 'restart_session', return_value={'ok': True}):
				self.assertEqual({'ok': True}, fman_ui._run(restart_args))
			self.assertEqual('v3.0.0', json.loads(
				first_manifest.read_text(encoding='utf-8'))['plugins'][0][
					'latest_version'])

	def test_release_switch_refuses_non_fixture_sessions(self):
		args = parser().parse_args([
			'plugin-update-release', 'v3.0.0', '--session', 'normal'])
		with patch.object(fman_ui, '_read_current', return_value={
			'session_id': 'normal', 'profile': 'profile',
		}):
			with self.assertRaisesRegex(RuntimeError, 'update-fixture'):
				fman_ui._run(args)

	def test_release_switch_parser_accepts_only_fixed_releases(self):
		args = parser().parse_args([
			'plugin-update-release', 'v2.0.0', '--session', 'chosen'])
		self.assertEqual('plugin-update-release', args.action)
		self.assertEqual('v2.0.0', args.version)
		with self.assertRaises(SystemExit):
			parser().parse_args([
				'plugin-update-release', 'v4.0.0', '--session', 'chosen'])
		with self.assertRaises(SystemExit):
			parser().parse_args(['plugin-update-release', 'v2.0.0'])

	def test_release_switch_rejects_unowned_manifest_and_write_failure(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp) / 'profile'
			manifest = seed_plugin_update_fixtures(profile)
			before = manifest.read_bytes()
			with self.assertRaisesRegex(ValueError, 'outside its session'):
				advance_plugin_update_release(
					profile, manifest.parent.parent / 'other.json', 'v3.0.0')
			with patch('plugin_update_fixtures.os.replace',
					side_effect=OSError('write failed')):
				with self.assertRaisesRegex(OSError, 'write failed'):
					advance_plugin_update_release(profile, manifest, 'v3.0.0')
			self.assertEqual(before, manifest.read_bytes())


if __name__ == '__main__':
	main()
