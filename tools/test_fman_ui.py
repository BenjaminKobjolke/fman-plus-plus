import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest import main
from unittest import TextTestResult
from unittest import TextTestRunner
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'main' / 'python'))
import test_fman_ui_session_reaper
import test_fman_ui_session_staleness
import test_fman_ui_fixtures
import test_fman_ui_generated_fixtures
import test_fman_ui_network_share
import test_fman_ui_shortcuts
import test_fman_ui_launch
import test_fman_ui_frozen_launch
import test_fman_ui_plugin_updates
import test_fman_ui_binding_conflicts
import test_fman_ui_command_errors
import test_fman_ui_command_error_recording
import test_fman_ui_recording_launch
import test_fman_ui_startup_prompts
import test_fman_ui_startup_fixtures
import test_fman_ui_restart
import test_fman_ui_build_info
import test_fman_ui_guards
import test_fman_ui_guard_regressions
import test_fman_ui_window_size
import test_fman_ui_process_launch
import test_fman_ui_installer
import test_fman_ui_installer_session
import test_fman_ui_recycle_cleanup
import test_fman_ui_driver
import test_fman_ui_driver_actions
import test_fman_ui_listing_check
import test_fman_ui_session_api
import test_fman_ui_driver_close
import test_fman_ui_driver_devices
import test_fman_ui_readouts
import test_fman_ui_status_check
import test_fman_ui_session_select
import test_fman_ui_test_editor
import test_fman_ui_frames
import test_fman_ui_terminal_windows
import test_fman_ui_theme_reload
import test_profile_scrolling
from parser import parser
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

	def test_plugin_info_fixtures_reach_the_isolated_fman_process(self):
		with tempfile.TemporaryDirectory() as temp:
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



class StdoutTestResult(TextTestResult):
	"""Report active tests periodically while keeping unittest's output."""

	progress_interval_seconds = 30

	def startTest(self, test):
		self._test_started_at = time.monotonic()
		self._test_finished = threading.Event()
		super().startTest(test)
		self._schedule_progress(test)

	def stopTest(self, test):
		self._test_finished.set()
		self._progress_timer.cancel()
		super().stopTest(test)

	def _schedule_progress(self, test):
		self._progress_timer = threading.Timer(
			self.progress_interval_seconds, self._report_progress, (test,))
		self._progress_timer.daemon = True
		self._progress_timer.start()

	def _report_progress(self, test):
		if self._test_finished.is_set():
			return
		elapsed = int(time.monotonic() - self._test_started_at)
		self.stream.writeln(
			"Still running: {} ({}s elapsed)".format(test.id(), elapsed))
		self.stream.flush()
		self._schedule_progress(test)


class StdoutTestRunner(TextTestRunner):
	"""Send unittest progress to stdout for the Tickets Watcher timeline."""

	def __init__(self, **kwargs):
		super().__init__(stream=sys.stdout, resultclass=StdoutTestResult, **kwargs)


def load_tests(loader, tests, pattern):
	tests.addTests(loader.loadTestsFromTestCase(FmanUiRootTest))
	tests.addTests(loader.loadTestsFromTestCase(FmanUiParserTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_driver.FmanUiTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_driver_actions.FmanUiActionTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_listing_check.ListingCheckTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_session_api.SessionApiTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_session_api.ListingCheckDispatchIntegrationTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_driver_close.FmanUiCloseTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_driver_devices.FmanUiDeviceTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_readouts.FmanUiReadoutTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_status_check.StatusCheckTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_recycle_cleanup.RecycleCleanupTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_session_reaper.SessionReaperTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_session_staleness.SessionStalenessTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_fixtures.FixturesTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_generated_fixtures.GeneratedFixturesTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_network_share.NetworkShareTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_shortcuts.ShortcutFixturesTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_launch.FmanUiLaunchTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_frozen_launch.FrozenLaunchTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_plugin_updates.PluginUpdateFixturesTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_binding_conflicts.BindingConflictFixtureTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_command_errors.CommandErrorFixtureDriverTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_command_error_recording.CommandErrorRecordingTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_recording_launch.RecordingLaunchTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_startup_prompts.StartupPromptsTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_startup_fixtures.StartupFixturesTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_restart.FmanUiRestartTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_build_info.BuildInfoTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_guards.GuardsTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_guard_regressions.GuardRegressionTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_process_launch.ProcessLaunchTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_installer.InstallerParserTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_installer.InstallerSnapshotTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_installer_session.InstallerSessionTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_window_size.WindowSizeTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_session_select.SessionSelectTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_frames.FrameCaptureTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_frames.FrameBurstTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_terminal_windows.TerminalWindowParserTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_terminal_windows.TerminalWindowDispatchTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_terminal_windows.TerminalWindowObservationTest))
	tests.addTests(loader.loadTestsFromTestCase(
		test_fman_ui_terminal_windows.TerminalWindowWindowsIntegrationTest))
	for case in (
			test_fman_ui_test_editor.TestEditorSettingTest,
			test_fman_ui_test_editor.TestEditorRecordTest,
			test_fman_ui_test_editor.EditorFileTest,
			test_fman_ui_test_editor.TestEditorParserTest,
			test_fman_ui_theme_reload.ThemeReloadTest):
		tests.addTests(loader.loadTestsFromTestCase(case))
	tests.addTests(loader.loadTestsFromTestCase(
		test_profile_scrolling.ProfileScrollingTest))
	return tests


if __name__ == '__main__':
	main(verbosity=2, testRunner=StdoutTestRunner)
