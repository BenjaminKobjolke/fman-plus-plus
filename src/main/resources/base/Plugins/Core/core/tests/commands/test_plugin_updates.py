from core.commands import CheckForPluginUpdates, ToggleCheckPluginUpdatesOnStartup
from core.commands.plugin_updates import CheckForPluginUpdates as CheckCommand
from core.commands.plugin_updates import \
	ToggleCheckPluginUpdatesOnStartup as ToggleCommand
from core.plugin_updates import PluginVersionStatus, VersionState
from fman import YES
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError


class CheckForPluginUpdatesTest(TestCase):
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
