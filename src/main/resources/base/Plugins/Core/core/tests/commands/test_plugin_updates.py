from core.commands import CheckForPluginUpdates, ToggleCheckPluginUpdatesOnStartup
from core.commands.plugin_updates import CheckForPluginUpdates as CheckCommand
from core.commands.plugin_updates import \
	ToggleCheckPluginUpdatesOnStartup as ToggleCommand
from core.plugin_updates import PluginVersionStatus, VersionState
from fman import YES
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError

import json
import io
import os
import shutil
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[9] / 'tools' / 'fman_ui'))


class CheckForPluginUpdatesTest(TestCase):
	def test_startup_listener_announces_each_release_once_and_accepts_update(self):
		from core.commands.fman_account import PluginSyncOnStartup
		from core.commands.plugin_updates import NO
		from plugin_update_fixtures import \
			advance_plugin_update_release, seed_plugin_update_fixtures
		# This test deliberately exercises the real update function; the surrounding
		# unit-test fixture replaces it for the smaller command cases below.
		self.patches['apply_update'].stop()
		with TemporaryDirectory() as root:
			profile = os.path.join(root, 'profile')
			os.makedirs(profile)
			manifest = seed_plugin_update_fixtures(Path(profile))
			settings = os.path.join(profile, 'Local', 'Settings.json')
			with open(settings, 'w', encoding='utf-8') as file:
				json.dump({'scripting_api': {
					'enabled': True, 'automation': True}}, file)
			thirdparty = os.path.join(profile, 'Plugins', 'Third-party')
			environment = {
				'FMAN_DATA_DIRECTORY': profile,
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': str(manifest),
			}
			announcements = {'announced': {}}
			alerts = []
			dispatched = []
			def install_archive(name, contents):
				destination = os.path.join(thirdparty, name)
				os.makedirs(destination)
				with TemporaryDirectory(dir=thirdparty) as unpacked:
					with zipfile.ZipFile(io.BytesIO(contents)) as archive:
						archive.extractall(unpacked)
					shutil.copytree(os.path.join(unpacked, name), destination,
						dirs_exist_ok=True)
				return destination
			def show_alert(message, *args, **kwargs):
				alerts.append(message)
				return (NO, YES, None)[len(alerts) - 1]
			def run_startup(enabled):
				from core.commands import fman_account
				from core.plugin_updates import check_installed
				fman_account._STARTUP_SYNC_STARTED = False
				lookup = __import__(
					'core.plugin_installation', fromlist=[
						'_get_thirdparty_plugins'])._get_thirdparty_plugins
				with patch('core.commands.plugin_updates.is_enabled',
					return_value=enabled), patch(
					'core.plugin_list.FMAN_VERSION', '2.1.4'), patch(
					'core.commands.plugin_updates._get_thirdparty_plugins',
					wraps=lookup) as plugin_lookup, patch(
					'core.commands.plugin_updates.apply_update',
					wraps=__import__('core.plugin_updates',
						fromlist=['apply_update']).apply_update), patch(
					'core.commands.plugin_updates.check_installed',
					wraps=check_installed) as check_plugins, patch(
					'core.commands.plugin_updates.load_json',
					side_effect=lambda _name, default=None: announcements), patch(
					'core.commands.plugin_updates.save_json') as save_json, patch(
					'core.commands.plugin_updates.show_alert',
					side_effect=show_alert), patch(
					'core.commands.plugins.StatusMessage'), patch(
					'core.plugin_installation._THIRDPARTY_PLUGINS_DIR',
					thirdparty), patch('core.plugin_updates.remove_plugin_dir',
					side_effect=shutil.rmtree), patch(
					'core.plugin_updates.install_zip',
					side_effect=install_archive), patch(
					'core.plugin_updates.load_installed_plugin',
					return_value=True), patch(
					'core.plugin_updates.record_install') as record_install:
					def dispatch(name, kwargs=None):
						dispatched.append((name, kwargs))
						if name == 'check_for_plugin_updates':
							CheckCommand(None)(**(kwargs or {}))
					with patch(
						'core.commands.fman_account.run_application_command',
						side_effect=dispatch):
						PluginSyncOnStartup(None).on_path_changed()
				self.assertIn(('check_for_plugin_updates', {'silent': True}),
					dispatched)
				return (plugin_lookup.call_count, save_json, record_install,
					check_plugins.call_args)
			with patch.dict(os.environ, environment, clear=True):
				off_lookup_count, _, _, _ = run_startup(False)
				self.assertEqual(0, off_lookup_count)
				_, save_json, _, check_call = run_startup(True)
				save_json.assert_called_once_with('Plugin Update Check.json')
				self.assertIsNotNone(check_call)
				self.assertEqual({'announced': {
					'FmanOutdatedPluginFixture': 'v2.0.0'}}, announcements)
				run_startup(True)  # Same release is quiet after restart.
				self.assertEqual(1, len(alerts))
				advance_plugin_update_release(Path(profile), manifest, 'v3.0.0')
				_, save_json, _, _ = run_startup(True)  # New release is accepted.
				save_json.assert_called_once_with('Plugin Update Check.json')
				self.assertEqual(3, len(alerts))
				self.assertIn('Updated:', alerts[2])
				outdated = os.path.join(
					thirdparty, 'FmanOutdatedPluginFixture')
				from core.plugin_updates import installed_ref
				self.assertEqual('v3.0.0', installed_ref(outdated), alerts[2])
				current = os.path.join(thirdparty, 'FmanCurrentPluginFixture')
				self.assertEqual('v2.0.0', installed_ref(current))
				run_startup(True)  # No outdated fixtures remain.
				self.assertEqual(3, len(alerts))

	def setUp(self):
		self.patches = {}
		for name in (
			'is_enabled', '_get_thirdparty_plugins', 'check_installed',
			'show_alert', 'load_json', 'save_json',
			'apply_update'
		):
			patcher = patch('core.commands.plugin_updates.' + name)
			self.patches[name] = patcher.start()
			self.addCleanup(patcher.stop)
		status_message = patch('core.commands.plugins.StatusMessage')
		self.patches['StatusMessage'] = status_message.start()
		self.addCleanup(status_message.stop)
		self.patches['is_enabled'].return_value = True
		self.patches['_get_thirdparty_plugins'].return_value = ['/plugins/Plugin']
		self.patches['load_json'].return_value = {}

	def test_silent_setting_off_does_not_check_plugins(self):
		self.patches['is_enabled'].return_value = False
		CheckCommand(None)(silent=True)
		self.patches['check_installed'].assert_not_called()
		self.patches['show_alert'].assert_not_called()

	def test_up_to_date_run_lists_installed_and_server_versions(self):
		self.patches['check_installed'].return_value = (
			_status('Plugin', 'v2', 'v2', VersionState.UP_TO_DATE),
		)
		CheckCommand(None)()
		self.patches['show_alert'].assert_called_once()
		message = self.patches['show_alert'].call_args.args[0]
		self.assertIn('Plugin: installed v2 · latest v2', message)
		self.assertIn('All plugins are up to date.', message)

	def test_already_announced_update_is_not_shown_again_silently(self):
		self.patches['check_installed'].return_value = (
			_status('Plugin', 'v1', 'v2', VersionState.UPDATE_AVAILABLE),
		)
		self.patches['load_json'].return_value = {'announced': {'Plugin': 'v2'}}
		CheckCommand(None)(silent=True)
		self.patches['show_alert'].assert_not_called()

	def test_yes_updates_outdated_plugins_and_continues_after_failure(self):
		self.patches['check_installed'].return_value = (
			_status('First', 'v1', 'v2', VersionState.UPDATE_AVAILABLE),
			_status('Broken', 'v1', 'v3', VersionState.UPDATE_AVAILABLE),
			_status('Current', 'v2', 'v2', VersionState.UP_TO_DATE),
		)
		self.patches['show_alert'].return_value = YES
		self.patches['apply_update'].side_effect = (True, URLError('offline'))
		CheckCommand(None)()
		self.assertEqual(2, self.patches['apply_update'].call_count)
		self.assertIn('First', self.patches['show_alert'].call_args.args[0])
		self.assertIn('Broken', self.patches['show_alert'].call_args.args[0])


class ToggleCheckPluginUpdatesOnStartupTest(TestCase):
	def test_toggle_flips_setting_and_reports_state(self):
		self.assertIs(CheckForPluginUpdates, CheckCommand)
		self.assertIs(ToggleCheckPluginUpdatesOnStartup, ToggleCommand)
		with (
			patch('core.commands.plugin_updates.is_enabled', side_effect=(True, False)),
			patch('core.commands.plugin_updates.save_setting') as save_setting,
			patch('core.commands.plugin_updates.show_status_message') as show_status,
		):
			command = ToggleCommand(None)
			command()
			command()
		save_setting.assert_has_calls([
			(('Core Settings.json', 'check_plugin_updates_on_startup', False),),
			(('Core Settings.json', 'check_plugin_updates_on_startup', True),),
		])
		show_status.assert_has_calls([
			(('Plugin update check on startup: off',), {'timeout_secs': 3}),
			(('Plugin update check on startup: on',), {'timeout_secs': 3}),
		])


def _status(name, installed, latest, state):
	return PluginVersionStatus(
		name, '/plugins/' + name, installed, latest, state, object()
	)
