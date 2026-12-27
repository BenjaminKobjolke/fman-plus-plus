import os
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'main' / 'python'))
import test_fman_ui_session_reaper
import test_fman_ui_session_staleness
import test_fman_ui_session_phone
import test_fman_ui_fixtures
import test_fman_ui_deep_files
import test_fman_ui_generated_fixtures
import test_fman_ui_document_fixtures
import test_fman_ui_document_integration
import test_fman_ui_document_opening
import test_fman_ui_network_share
import test_fman_ui_shortcuts
import test_fman_ui_launch
import test_fman_ui_launch_cleanup
import test_fman_ui_launch_cleanup_integration
from test_fman_ui_launch_directory_cleanup_integration import DIRECTORY_CLEANUP_TESTS
import test_fman_ui_launch_fixtures
import test_fman_ui_frozen_launch
import test_fman_ui_plugin_updates
import test_fman_ui_binding_conflicts
import test_fman_ui_command_errors
from test_fman_ui_sync_fixture import SYNC_FIXTURE_TESTS
from test_fman_ui_sync_cleanup_integration import SyncFixtureCleanupIntegrationTest
from test_fman_ui_sync_feedback_integration import SyncFixtureFeedbackIntegrationTest
from test_fman_ui_sync_integration import SyncFixtureIntegrationTest
from test_fman_ui_sync_result_check import SyncResultCheckTest
import test_fman_ui_command_error_recording
import test_fman_ui_recording_launch
import test_fman_ui_startup_prompts
import test_fman_ui_startup_fixtures
import test_fman_ui_restart
import test_fman_ui_restart_observation
import test_fman_ui_build_info
import test_fman_ui_guards
import test_fman_ui_guard_regressions
import test_fman_ui_window_size
import test_fman_ui_process_launch
import test_fman_ui_installer
import test_fman_ui_installer_session
import test_fman_ui_recycle_cleanup
import test_fman_ui_cleanup_stages
import test_fman_ui_session_cleanup
import test_fman_ui_mapped_drive
import test_fman_ui_driver
import test_fman_ui_driver_actions
import test_fman_ui_listing_check
import test_fman_ui_session_api
import test_fman_ui_driver_close
import test_fman_ui_close_missing
import test_fman_ui_close_ownership
import test_fman_ui_cleanup_concurrency
import test_fman_ui_session_folder
import test_fman_ui_driver_devices
import test_fman_ui_readouts
import test_fman_ui_context_menu
import test_fman_ui_rename_quit_integration
import test_fman_ui_status_check
import test_fman_ui_paced_typing
import test_fman_ui_paced_typing_integration
import test_fman_ui_session_select
import test_fman_ui_test_editor
import test_fman_ui_frames
import test_fman_ui_terminal_windows
import test_fman_ui_global_hotkey
import test_fman_ui_global_hotkey_command
import test_fman_ui_global_hotkey_refusals
import test_fman_ui_global_hotkey_windows
import test_fman_ui_theme_reload
import test_fman_ui_wheel
import test_profile_scrolling
from parser import parser
from stdout_test_runner import StdoutTestRunner
import fman_ui


class FmanUiRootTest(TestCase):
	def test_uses_system_temp_directory_when_temp_is_unset(self):
		with patch.dict(os.environ), \
			patch.object(tempfile, 'gettempdir', return_value='system-temp'):
			os.environ.pop('TEMP', None)
			self.assertEqual(
				(Path('system-temp') / 'fman-ui').resolve(), fman_ui._root())

	def test_resolves_a_symlinked_temp_directory(self):
		# macOS's $TMPDIR is under /var, a link to /private/var, and fman
		# reports the resolved folders the driver opened.
		with tempfile.TemporaryDirectory() as temporary:
			real = Path(temporary).resolve() / 'real'
			real.mkdir()
			link = Path(temporary) / 'link'
			link.symlink_to(real, target_is_directory=True)
			with patch.dict(os.environ, {'TEMP': str(link)}):
				self.assertEqual(real / 'fman-ui', fman_ui._root())


class FmanUiParserTest(TestCase):
	def test_clipboard_check_options_and_session(self):
		args = parser().parse_args(['clipboard-check', '--pane', '1',
			'--forward-slashes', '--session', 'session-1'])
		self.assertEqual(('clipboard-check', 1, True, 'session-1'),
			(args.action, args.pane, args.forward_slashes, args.session))
		defaults = parser().parse_args(['clipboard-check'])
		self.assertEqual((0, False),
			(defaults.pane, defaults.forward_slashes))

	def test_accepts_hover_and_window(self):
		hover = parser().parse_args(['hover', '--x', '1', '--y', '2'])
		window = parser().parse_args([
			'window', '--width', '800', '--height', '600'])
		self.assertEqual(('hover', 1, 2, 500), (
			hover.action, hover.x, hover.y, hover.settle))
		self.assertEqual(('window', 800, 600), (
			window.action, window.width, window.height))

	def test_accepts_large_and_core_settings(self):
		args = parser().parse_args([
			'launch', '--large', '5000', '--core-settings', '{}'])
		self.assertEqual(5000, args.large)
		self.assertEqual('{}', args.core_settings)
		self.assertFalse(args.large_text)

	def test_accepts_large_text_above_two_hundred_thousand_files(self):
		args = parser().parse_args([
			'launch', '--large', '250000', '--large-text'])
		self.assertEqual(250000, args.large)
		self.assertTrue(args.large_text)

	def test_accepts_deep(self):
		args = parser().parse_args(['launch', '--deep', '10'])
		self.assertEqual(10, args.deep)

	def test_accepts_archive(self):
		args = parser().parse_args(['launch', '--archive', '500'])
		self.assertEqual(500, args.archive)
		self.assertEqual(0, parser().parse_args(['launch']).archive)

	def test_accepts_archive_large_file(self):
		self.assertTrue(parser().parse_args(
			['launch', '--archive', '3', '--archive-large-file']
		).archive_large_file)
		self.assertFalse(parser().parse_args(
			['launch', '--archive', '3']
		).archive_large_file)

	def test_accepts_network_share(self):
		self.assertTrue(parser().parse_args(
			['launch', '--network-share']).network_share)
		self.assertFalse(parser().parse_args(['launch']).network_share)

	def test_accepts_shortcuts(self):
		self.assertTrue(parser().parse_args(
			['launch', '--shortcuts']).shortcuts)
		self.assertFalse(parser().parse_args(['launch']).shortcuts)

	def test_accepts_previous_version(self):
		args = parser().parse_args([
			'launch', '--previous-version', '1.0.0'])
		self.assertEqual('1.0.0', args.previous_version)

	def test_accepts_first_start(self):
		args = parser().parse_args(['launch', '--first-start'])
		self.assertTrue(args.first_start)

	def test_accepts_demo_id(self):
		args = parser().parse_args(['launch', '--demo', '1'])
		self.assertEqual(1, args.demo)

	def test_accepts_drop_plugin_and_drop_command(self):
		launch = parser().parse_args(['launch', '--drop-plugin'])
		drop = parser().parse_args([
			'drop', '--file', 'one.txt', '--file', 'two.txt', '--pane', '1',
			'--onto', 'folder', '--move', '--settle', '1000'])
		self.assertTrue(launch.drop_plugin)
		self.assertEqual(('drop', ['one.txt', 'two.txt'], 1, 'folder', True,
			False, 1000), (
			drop.action, drop.file, drop.pane, drop.onto, drop.move,
			drop.copy, drop.settle))

	def test_accepts_platform_test_plugin(self):
		self.assertTrue(parser().parse_args(
			['launch', '--platform-test-plugin']).platform_test_plugin)
		self.assertFalse(parser().parse_args(
			['launch']).platform_test_plugin)

	def test_accepts_favorites_plugin(self):
		self.assertTrue(parser().parse_args(
			['launch', '--favorites-plugin']).favorites_plugin)
		self.assertFalse(parser().parse_args(
			['launch']).favorites_plugin)

	def test_accepts_plugin_info_fixtures(self):
		self.assertTrue(parser().parse_args(
			['launch', '--plugin-info-fixtures']).plugin_info_fixtures)
		self.assertFalse(parser().parse_args(
			['launch']).plugin_info_fixtures)


def load_tests(loader, tests, pattern):
	for case in (
			FmanUiRootTest,
			FmanUiParserTest,
			test_fman_ui_driver.FmanUiTest,
			test_fman_ui_driver_actions.FmanUiActionTest,
			test_fman_ui_listing_check.ListingCheckTest,
			test_fman_ui_session_api.SessionApiTest,
			test_fman_ui_session_api.ListingCheckDispatchIntegrationTest,
			test_fman_ui_driver_close.FmanUiCloseTest,
			test_fman_ui_close_missing.CloseMissingSessionTest,
			test_fman_ui_close_ownership.CloseOwnershipTest,
			test_fman_ui_cleanup_concurrency.CleanupConcurrencyTest,
			test_fman_ui_driver_devices.FmanUiDeviceTest,
			test_fman_ui_readouts.FmanUiReadoutTest,
			test_fman_ui_context_menu.ContextMenuDriverTest,
			test_fman_ui_rename_quit_integration.RenameQuitIntegrationTest,
			test_fman_ui_status_check.StatusCheckTest,
			SyncResultCheckTest,
			test_fman_ui_paced_typing.PacedTypingTest,
			test_fman_ui_paced_typing_integration.PacedTypingIntegrationTest,
			test_fman_ui_recycle_cleanup.RecycleCleanupTest,
			test_fman_ui_cleanup_stages.CleanupStagesTest,
			test_fman_ui_session_folder.SessionFolderTest,
			test_fman_ui_session_cleanup.SessionCleanupIntegrationTest,
			test_fman_ui_mapped_drive.MappedDriveTest,
			test_fman_ui_session_reaper.SessionReaperTest,
			test_fman_ui_session_staleness.SessionStalenessTest,
			test_fman_ui_session_phone.SessionVirtualPhoneTest,
			test_fman_ui_fixtures.FixturesTest,
			test_fman_ui_generated_fixtures.GeneratedFixturesTest,
			test_fman_ui_deep_files.DeepFixtureFilesTest,
			test_fman_ui_deep_files.DeepFixtureLaunchTest,
			test_fman_ui_document_fixtures.DocumentFixturesTest,
			test_fman_ui_document_fixtures.DocumentFixtureLaunchTest,
			test_fman_ui_document_opening.DocumentOpeningTest,
			test_fman_ui_document_integration.DocumentReceiptCliTest,
			test_fman_ui_document_integration.DocumentEnterRoutingTest,
			test_fman_ui_document_integration.DocumentBackgroundSearchTest,
			test_fman_ui_network_share.NetworkShareTest,
			test_fman_ui_shortcuts.ShortcutFixturesTest,
			test_fman_ui_launch.FmanUiLaunchTest,
			test_fman_ui_launch_cleanup.LaunchCleanupTest,
			test_fman_ui_launch_cleanup_integration.LaunchCleanupWorkerTest,
			test_fman_ui_launch_cleanup_integration.LaunchCleanupRenameQuitTest,
			*DIRECTORY_CLEANUP_TESTS,
			test_fman_ui_launch_fixtures.LaunchFixturesTest,
			test_fman_ui_frozen_launch.FrozenLaunchTest,
			test_fman_ui_plugin_updates.PluginUpdateFixturesTest,
			test_fman_ui_binding_conflicts.BindingConflictFixtureTest,
			test_fman_ui_command_errors.CommandErrorFixtureDriverTest,
			*SYNC_FIXTURE_TESTS,
			SyncFixtureIntegrationTest,
			SyncFixtureCleanupIntegrationTest,
			SyncFixtureFeedbackIntegrationTest,
			test_fman_ui_command_error_recording.CommandErrorRecordingTest,
			test_fman_ui_recording_launch.RecordingLaunchTest,
			test_fman_ui_startup_prompts.StartupPromptsTest,
			test_fman_ui_startup_fixtures.StartupFixturesTest,
			test_fman_ui_restart.FmanUiRestartTest,
			test_fman_ui_build_info.BuildInfoTest,
			test_fman_ui_guards.GuardsTest,
			test_fman_ui_guard_regressions.GuardRegressionTest,
			test_fman_ui_process_launch.ProcessLaunchTest,
			test_fman_ui_installer.InstallerParserTest,
			test_fman_ui_installer.InstallerSnapshotTest,
			test_fman_ui_installer_session.InstallerSessionTest,
			test_fman_ui_window_size.WindowSizeTest,
			test_fman_ui_session_select.SessionSelectTest,
			test_fman_ui_frames.FrameCaptureTest,
			test_fman_ui_frames.FrameBurstTest,
			test_fman_ui_terminal_windows.TerminalWindowParserTest,
			test_fman_ui_terminal_windows.TerminalWindowDispatchTest,
			test_fman_ui_terminal_windows.TerminalWindowObservationTest,
			test_fman_ui_terminal_windows.TerminalWindowWindowsIntegrationTest,
			test_fman_ui_test_editor.TestEditorSettingTest,
			test_fman_ui_test_editor.TestEditorRecordTest,
			test_fman_ui_test_editor.EditorFileTest,
			test_fman_ui_test_editor.TestEditorParserTest,
			test_fman_ui_restart_observation.RestartObservationTest,
			test_fman_ui_global_hotkey.GlobalHotkeyCheckTest,
			test_fman_ui_global_hotkey_refusals.GlobalHotkeyRefusalTest,
			test_fman_ui_global_hotkey_command.SystemKeyboardTest,
			test_fman_ui_global_hotkey_command.GlobalHotkeyCommandTest,
			test_fman_ui_global_hotkey_windows.NativeAdapterTest,
			test_fman_ui_global_hotkey_windows.NativeGlobalHotkeyIntegrationTest,
			test_fman_ui_theme_reload.ThemeReloadTest,
			test_fman_ui_wheel.WheelDriverTest,
			test_profile_scrolling.ProfileScrollingTest):
		tests.addTests(loader.loadTestsFromTestCase(case))
	return tests

if __name__ == '__main__':
	main(verbosity=2, testRunner=StdoutTestRunner)
