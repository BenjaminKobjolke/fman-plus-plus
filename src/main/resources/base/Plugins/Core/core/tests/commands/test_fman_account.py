from core import commands as exported_commands
from core.commands import fman_account as commands
from core.fman_api import AccountInfo, FmanApiError
from core.plugin_list import PluginListEntry, PluginOs, PluginSource
from core.plugin_sync import SyncPlan, SyncState
from fman import NO, OK, YES
from unittest import TestCase
from unittest.mock import Mock, call, patch


class AccountCommandsTest(TestCase):
	def setUp(self):
		self.patches = {}
		for name in (
			'is_signed_in', 'sign_in', 'clear_token', 'signed_in_client',
			'SyncState.load', 'SyncState.save',
			'compute_sync', 'PluginSyncDialog', 'show_alert',
			'show_status_message', 'show_sync_result', 'entry_for_installed',
			'_get_thirdparty_plugins', 'install_zip', 'record_installation',
			'load_installed_plugin', 'remove_plugin_dir',
			'run_application_command', 'repo_for_location', 'repo_for_installed',
			'sync_settings',
		):
			p = patch('core.commands.fman_account.' + name)
			self.patches[name] = p.start()
			self.addCleanup(p.stop)
		self.command = commands.SyncPlugins(None)
		self.client = Mock()
		self.patches['signed_in_client'].return_value = self.client
		self.client.get_plugin_list.return_value = ()
		self.client.download_release.return_value = b'zip'
		self.patches['SyncState.load'].return_value = SyncState()
		self.patches['compute_sync'].return_value = SyncPlan()
		self.patches['_get_thirdparty_plugins'].return_value = []
		self.patches['sync_settings'].return_value = None

	def test_sign_in_shows_account_email(self):
		result = Mock(email='person@example.com')
		self.patches['sign_in'].return_value = result
		commands.SignInToFmanAccount(None)()
		self.patches['show_alert'].assert_called_once_with(
			'Signed in to fman account: person@example.com'
		)
		self.patches['run_application_command'].assert_called_once_with(
			'sync_settings'
		)

	def test_account_commands_are_visible_only_in_the_matching_state(self):
		self.patches['is_signed_in'].return_value = False
		self.assertTrue(commands.SignInToFmanAccount(None).is_visible())
		self.assertFalse(commands.SignOutOfFmanAccount(None).is_visible())
		self.assertFalse(commands.ShowFmanAccount(None).is_visible())

		self.patches['is_signed_in'].return_value = True
		self.assertFalse(commands.SignInToFmanAccount(None).is_visible())
		self.assertTrue(commands.SignOutOfFmanAccount(None).is_visible())
		self.assertTrue(commands.ShowFmanAccount(None).is_visible())

	def test_fman_account_shows_name_and_email_and_signs_out_when_selected(self):
		self.client.me.return_value = AccountInfo('person@example.com', 'Person')
		self.patches['show_alert'].return_value = YES

		commands.ShowFmanAccount(None)()

		self.patches['show_alert'].assert_called_once_with(
			'Signed in to fman account as Person person@example.com',
			OK | YES, OK, button_texts={YES: 'Sign out'}
		)
		self.patches['run_application_command'].assert_called_once_with(
			'sign_out_of_fman_account'
		)

	def test_fman_account_reports_when_signed_out(self):
		self.patches['signed_in_client'].return_value = None

		commands.ShowFmanAccount(None)()

		self.patches['show_status_message'].assert_called_once_with(
			'Signed out of fman account'
		)
		self.patches['show_alert'].assert_not_called()

	def test_fman_account_reports_api_error(self):
		self.client.me.side_effect = FmanApiError('offline')

		commands.ShowFmanAccount(None)()

		self.patches['show_status_message'].assert_called_once_with(
			'Could not load fman account: offline'
		)
		self.patches['show_alert'].assert_not_called()

	def test_sign_out_clears_token(self):
		commands.SignOutOfFmanAccount(None)()
		self.patches['clear_token'].assert_called_once_with()

	def test_manual_settings_sync_announces_start_and_result(self) -> None:
		self.patches['sync_settings'].return_value = 'x'
		activity = Mock()
		for name in ('show_status_message', 'sync_settings', 'show_sync_result'):
			activity.attach_mock(self.patches[name], name)
		command = commands.SyncSettings(None)
		command()
		self.assertEqual(
			[
				call.show_status_message('Syncing settings...'),
				call.sync_settings(self.client),
				call.show_sync_result('x'),
			],
			activity.mock_calls,
		)

	def test_silent_settings_sync_keeps_result_quiet(self) -> None:
		self.patches['sync_settings'].return_value = 'x'
		commands.SyncSettings(None)(silent=True)
		self.patches['sync_settings'].assert_called_once_with(self.client)
		self.patches['show_status_message'].assert_not_called()
		self.patches['show_sync_result'].assert_not_called()

	def test_settings_sync_without_summary_shows_no_result(self) -> None:
		commands.SyncSettings(None)()
		self.patches['show_status_message'].assert_called_once_with(
			'Syncing settings...'
		)
		self.patches['show_sync_result'].assert_not_called()

	def test_sync_settings_command_is_quiet_when_silent_and_signed_out(self):
		self.patches['signed_in_client'].return_value = None
		commands.SyncSettings(None)(silent=True)
		self.patches['show_status_message'].assert_not_called()
		self.patches['sync_settings'].assert_not_called()

	def test_manual_plugin_sync_announces_start_and_empty_plan_result(self) -> None:
		self.command()
		self.patches['SyncState.save'].assert_called_once_with()
		self.patches['show_status_message'].assert_called_once_with(
			'Syncing plugins...'
		)
		self.patches['show_sync_result'].assert_called_once_with(
			'Plugins are up to date'
		)

	def test_silent_plugin_sync_keeps_empty_plan_quiet(self) -> None:
		self.command(silent=True)
		self.patches['show_alert'].assert_not_called()
		self.patches['show_status_message'].assert_not_called()
		self.patches['show_sync_result'].assert_not_called()

	def test_signed_out_shows_status_and_stops(self):
		self.patches['signed_in_client'].return_value = None
		self.command()
		self.patches['show_status_message'].assert_called_once_with(
			'Signed out of fman account'
		)
		self.patches['compute_sync'].assert_not_called()

	def test_silent_signed_out_is_quiet_and_stops(self):
		self.patches['signed_in_client'].return_value = None
		self.command(silent=True)
		self.patches['show_status_message'].assert_not_called()
		self.patches['show_alert'].assert_not_called()
		self.patches['compute_sync'].assert_not_called()

	def test_upload_and_remote_delete_are_applied_without_prompts(self):
		entry = _entry('Upload')
		self.patches['compute_sync'].return_value = SyncPlan(
			to_upload=(entry,), to_delete=('Delete',)
		)
		self.command(silent=True)
		self.client.put_plugin.assert_called_once_with(entry)
		self.client.delete_plugin.assert_called_once_with('Delete')
		self.patches['PluginSyncDialog'].assert_not_called()
		self.patches['show_alert'].assert_not_called()

	def test_remote_install_uses_checked_entry_and_catalog_version(self):
		entry = _entry('Remote', source=PluginSource.CATALOG)
		self.patches['compute_sync'].return_value = SyncPlan(to_install=(entry,))
		dialog = self.patches['PluginSyncDialog'].return_value
		dialog.exec_.return_value = 1
		dialog.selected_entries.return_value = (entry,)
		self.patches['install_zip'].return_value = 'plugin-dir'
		self.patches['load_installed_plugin'].return_value = True
		self.command(silent=True)
		self.client.download_release.assert_called_once_with('Remote', 'v1')
		self.patches['install_zip'].assert_called_once_with('Remote', b'zip')
		self.patches['record_installation'].assert_called_once_with(
			'plugin-dir', 'Remote', 'v1', source='catalog'
		)

	def test_failed_install_keeps_error_status_message(self) -> None:
		entry = _entry('Remote', source=PluginSource.CATALOG)
		self.patches['compute_sync'].return_value = SyncPlan(to_install=(entry,))
		dialog = self.patches['PluginSyncDialog'].return_value
		dialog.exec_.return_value = 1
		dialog.selected_entries.return_value = (entry,)
		self.patches['install_zip'].side_effect = OSError('could not extract archive')

		self.command()

		self.assertEqual(
			[
				call('Syncing plugins...'),
				call('Could not sync plugins: could not extract archive'),
			],
			self.patches['show_status_message'].call_args_list,
		)
		self.patches['show_sync_result'].assert_not_called()

	def test_remote_gitlab_install_uses_location_and_source(self):
		entry = _entry('Remote', source=PluginSource.GITLAB)
		self.patches['compute_sync'].return_value = SyncPlan(to_install=(entry,))
		dialog = self.patches['PluginSyncDialog'].return_value
		dialog.exec_.return_value = 1
		dialog.selected_entries.return_value = (entry,)
		self.patches['install_zip'].return_value = 'plugin-dir'
		self.patches['repo_for_location'].return_value = Mock(
			download_zipball=Mock(return_value=b'zip')
		)
		self.command(silent=True)
		self.patches['repo_for_location'].assert_called_once_with(
			PluginSource.GITLAB, entry.location
		)
		self.patches['repo_for_location'].return_value.download_zipball.assert_called_once_with('v1')
		self.patches['record_installation'].assert_called_once_with(
			'plugin-dir', entry.location, 'v1', source='gitlab'
		)

	def test_remote_github_install_resolves_the_entry(self):
		entry = _entry('Remote', source=PluginSource.GITHUB)
		self.patches['compute_sync'].return_value = SyncPlan(to_install=(entry,))
		dialog = self.patches['PluginSyncDialog'].return_value
		dialog.exec_.return_value = 1
		dialog.selected_entries.return_value = (entry,)
		self.patches['install_zip'].return_value = 'plugin-dir'
		repo = self.patches['repo_for_installed'].return_value
		self.command(silent=True)
		self.patches['repo_for_installed'].assert_called_once_with(entry)
		repo.download_zipball.assert_called_once_with('v1')
		self.patches['record_installation'].assert_called_once_with(
			'plugin-dir', repo.url, 'v1', source=None
		)

	def test_declined_removal_leaves_plugin_installed(self):
		self.patches['compute_sync'].return_value = SyncPlan(
			to_remove=('Local',)
		)
		self.patches['show_alert'].return_value = NO
		self.command(silent=True)
		self.patches['show_alert'].assert_called_once()
		self.patches['remove_plugin_dir'].assert_not_called()

	def test_confirmed_removal_removes_plugins(self):
		self.patches['compute_sync'].return_value = SyncPlan(
			to_remove=('Local',)
		)
		self.patches['show_alert'].return_value = YES
		self.patches['_get_thirdparty_plugins'].return_value = ['plugins/Local']
		self.command(silent=True)
		self.patches['remove_plugin_dir'].assert_called_once_with('plugins/Local')

	def test_network_error_only_shows_status_message(self):
		self.client.get_plugin_list.side_effect = commands.FmanApiError('offline')
		self.command(silent=True)
		self.patches['show_status_message'].assert_called_once()
		self.patches['show_alert'].assert_not_called()

	def test_startup_listener_runs_once_silently(self):
		commands._STARTUP_SYNC_STARTED = False
		listener = commands.PluginSyncOnStartup(None)
		listener.on_path_changed()
		listener.on_path_changed()
		self.assertEqual(
			self.patches['run_application_command'].call_args_list,
			[
				(("sync_plugins", {'silent': True}),),
				(("sync_settings", {'silent': True}),),
				(("check_for_plugin_updates", {'silent': True}),),
			]
		)
		commands._STARTUP_SYNC_STARTED = False


class ToggleSyncResultDialogTest(TestCase):
	def test_exported_toggle_saves_and_reports_both_states(self) -> None:
		toggle = commands.ToggleSyncResultDialog
		self.assertIs(exported_commands.ToggleSyncResultDialog, toggle)
		self.assertEqual(('Toggle sync result dialog',), toggle.aliases)
		with (
			patch.object(
				commands, 'is_sync_result_dialog_enabled', side_effect=(True, False)
			),
			patch.object(commands, 'save_setting') as save_setting,
			patch.object(commands, 'show_status_message') as status,
		):
			command = toggle(None)
			command()
			command()
		self.assertEqual(
			[
				call('Core Settings.json', 'sync_result_dialog', False),
				call('Core Settings.json', 'sync_result_dialog', True),
			],
			save_setting.call_args_list,
		)
		self.assertEqual(
			[
				call('Sync result dialog: off', timeout_secs=3),
				call('Sync result dialog: on', timeout_secs=3),
			],
			status.call_args_list,
		)


def _entry(name, source=PluginSource.GITHUB):
	if source == PluginSource.CATALOG:
		location = name
	elif source == PluginSource.GITLAB:
		location = 'https://gitlab.com/example/' + name
	else:
		location = 'https://github.com/example/' + name
	return PluginListEntry(
		name, source, location, 'v1', PluginOs.WINDOWS, '2.1.4'
	)
