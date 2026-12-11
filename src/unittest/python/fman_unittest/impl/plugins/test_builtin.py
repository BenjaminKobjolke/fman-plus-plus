from fman import DirectoryPane
from fman.impl import incognito
from fman.impl.application_context import DevelopmentApplicationContext
from fman.impl.incognito import OFF_MESSAGE, ON_INCOGNITO_CHANGED, ON_MESSAGE
from fman.impl.pane_tabs import (
	ACTIVE_TAB_KEY, PaneTabs, TAB_NAMES_KEY, TABS_KEY, TabState
)
from fman.impl.plugins.builtin import BuiltinPlugin
from fman.impl.startup_status import StartupStatus
from fman.impl.theme_controller import ThemeController
from fman.impl.theme_watcher import ThemeWatcher
from fman.impl.util.settings import Settings
from os.path import join
from tempfile import TemporaryDirectory
from unittest import TestCase
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch
from PyQt5.QtWidgets import QMessageBox


class ToggleIncognitoTest(TestCase):
	def setUp(self):
		incognito.set_incognito(False)
		self.addCleanup(incognito.set_incognito, False)

	def _registered_commands(
		self, scripting_control, local_settings=None, metrics=None
	):
		commands = []
		with patch.object(
			BuiltinPlugin, '_register_application_command',
			side_effect=commands.append
		), patch.object(BuiltinPlugin, '_register_directory_pane_command'), \
			patch.object(BuiltinPlugin, '_register_file_system'), \
			patch.object(BuiltinPlugin, '_register_column'), \
			patch('fman.impl.plugins.builtin.is_mac', return_value=False):
			BuiltinPlugin(
				None, None, None, MagicMock(), scripting_control, None,
				*(MagicMock() for _ in range(7)),
				local_settings=local_settings or MagicMock(),
				metrics=metrics
			)
		return commands, {command.__name__: command for command in commands}

	def test_toggle_notifies_both_panes_and_updates_the_marker_and_message(self):
		commands, by_name = self._registered_commands(MagicMock())
		self.assertIn('ToggleIncognito', by_name)
		self.assertEqual(
			commands.index(by_name['ToggleIncognito']),
			commands.index(by_name['ToggleRightButtonSelection']) + 1)

		window = MagicMock()
		left = MagicMock(spec=DirectoryPane)
		right = MagicMock(spec=DirectoryPane)
		left.get_path.return_value = 'file://C:/a'
		left.get_file_under_cursor.return_value = 'file://C:/a/x.txt'
		right.get_path.return_value = 'file://C:/b'
		right.get_file_under_cursor.return_value = None
		left_tabs = PaneTabs(TabState('file://C:/a'))
		left_tabs.open_after_active(TabState('file://C:/a2'))
		left_tabs.activate(0)
		left._widget = MagicMock(**{'get_tabs.return_value': left_tabs})
		right._widget = MagicMock(**{
			'get_tabs.return_value': PaneTabs(TabState('file://C:/b'))
		})
		window.get_panes.return_value = [left, right]
		command = by_name['ToggleIncognito'](window)

		command()
		self.assertEqual(
			[{TABS_KEY: ['file://C:/a', 'file://C:/a2'],
			  TAB_NAMES_KEY: [None, None], ACTIVE_TAB_KEY: 0},
			 {TABS_KEY: ['file://C:/b'], TAB_NAMES_KEY: [None], ACTIVE_TAB_KEY: 0}],
			[state.tabs for state in incognito.get_pane_states()])
		left.set_path.assert_not_called()
		right.set_path.assert_not_called()
		left.get_path.return_value = 'file://C:/elsewhere-a'
		right.get_path.return_value = 'file://C:/elsewhere-b'
		left.place_cursor_at.side_effect = ValueError
		command()

		self.assertEqual(
			[left._broadcast.call_args_list, right._broadcast.call_args_list],
			[[call(ON_INCOGNITO_CHANGED, True),
			  call(ON_INCOGNITO_CHANGED, False)]] * 2)
		self.assertEqual(
			window._widget.set_incognito_marker_visible.call_args_list,
			[call(True), call(False)])
		self.assertEqual(
			window._widget.show_status_message.call_args_list,
			[call(ON_MESSAGE), call(OFF_MESSAGE)])
		self.assertEqual(left.set_path.call_count, 1)
		self.assertEqual(right.set_path.call_count, 1)
		self.assertEqual(left.set_path.call_args.args[0], 'file://C:/a')
		self.assertEqual(right.set_path.call_args.args[0], 'file://C:/b')
		left.set_path.call_args.args[1]()
		right.set_path.call_args.args[1]()
		left.place_cursor_at.assert_called_once_with('file://C:/a/x.txt')
		right.place_cursor_at.assert_not_called()
		self.assertEqual((), incognito.get_pane_states())

	def test_toggle_scripting_api_shows_controller_message(self):
		scripting_control = MagicMock()
		scripting_control.toggle.return_value = 'Scripting API on'
		_, by_name = self._registered_commands(scripting_control)
		command_class = by_name['ToggleScriptingApi']
		self.assertEqual(('Toggle scripting API',), command_class.aliases)
		window = MagicMock()
		command = command_class(window)
		command_class.__call__.__wrapped__(command)
		scripting_control.toggle.assert_called_once_with()
		window._widget.show_status_message.assert_called_once_with(
			'Scripting API on')

	def test_toggle_error_reports_flips_and_flushes_setting(self):
		settings = MagicMock()
		settings.get.side_effect = [False, True]
		_, commands = self._registered_commands(MagicMock(), settings)
		command_class = commands['ToggleErrorReports']
		self.assertEqual(('Toggle error reports',), command_class.aliases)
		window = MagicMock()
		command = command_class(window)

		command()
		command()

		self.assertEqual(
			settings.__setitem__.call_args_list,
			[call('error_reports', True), call('error_reports', False)])
		self.assertEqual(settings.flush.call_count, 2)
		self.assertEqual(
			window._widget.show_status_message.call_args_list,
			[call('Error reporting on.'), call('Error reporting off.')])

	def test_toggle_usage_metrics_applies_change_immediately(self):
		settings = MagicMock()
		settings.get.side_effect = [False, True]
		metrics = MagicMock()
		_, commands = self._registered_commands(
			MagicMock(), settings, metrics=metrics)
		command_class = commands['ToggleUsageMetrics']
		self.assertEqual(('Toggle usage statistics',), command_class.aliases)
		window = MagicMock()
		command = command_class(window)

		command()
		command()

		self.assertEqual(
			settings.__setitem__.call_args_list,
			[call('usage_metrics', True), call('usage_metrics', False)])
		self.assertEqual(settings.flush.call_count, 2)
		self.assertEqual(
			metrics.method_calls,
			[call.enable(), call.disable()])
		self.assertEqual(
			window._widget.show_status_message.call_args_list,
			[
				call('Usage statistics on.'),
				call('Usage statistics off.'),
			])

	def test_error_report_consent_is_deferred_until_after_first_run(self):
		context = self._startup_context(first_run=True)

		DevelopmentApplicationContext.on_main_window_shown(context)

		context.tour_controller.start.assert_called_once()
		context.main_window.show_alert.assert_not_called()

	def test_consent_choices_save_both_settings_and_flush(self):
		choices = (
			(QMessageBox.Yes, True, True),
			(QMessageBox.Apply, True, False),
			(QMessageBox.Retry, False, True),
			(QMessageBox.No, False, False),
		)
		for button, error_reports, usage_metrics in choices:
			with self.subTest(button=button):
				context = self._startup_context(first_run=False)
				context.main_window.show_alert.return_value = button

				DevelopmentApplicationContext.on_main_window_shown(context)

				self.assertEqual(
					context.local_settings.__setitem__.call_args_list,
					[call('error_reports', error_reports),
					 call('usage_metrics', usage_metrics)])
				context.local_settings.flush.assert_called_once_with()
				self.assertEqual(
					context.main_window.show_status_message.call_args,
					call(
						'Error reporting {}. Usage statistics {}.'.format(
							'on' if error_reports else 'off',
							'on' if usage_metrics else 'off')))
				if usage_metrics:
					context.metrics.enable.assert_called_once_with()
				else:
					context.metrics.disable.assert_called_once_with()

	def test_closing_consent_disables_both_settings(self):
		context = self._startup_context(first_run=False)
		context.main_window.show_alert.return_value = QMessageBox.Cancel

		DevelopmentApplicationContext.on_main_window_shown(context)

		self.assertEqual(
			context.local_settings.__setitem__.call_args_list,
			[call('error_reports', False), call('usage_metrics', False)])
		context.local_settings.flush.assert_called_once_with()
		context.main_window.show_status_message.assert_called_once_with(
			'Error reporting off. Usage statistics off.')
		context.metrics.disable.assert_called_once_with()

	def test_consent_prompt_uses_four_custom_buttons_and_defaults_to_accept_all(self):
		context = self._startup_context(first_run=False)

		DevelopmentApplicationContext.on_main_window_shown(context)

		kwargs = context.main_window.show_alert.call_args.kwargs
		self.assertEqual(
			context.main_window.show_alert.call_args.args[0],
			'Would you like to help improve fman by sending error reports, '
			'usage statistics, or both?')
		self.assertEqual(kwargs['default_button'], QMessageBox.Yes)
		self.assertEqual(
			kwargs['buttons'],
			QMessageBox.Yes | QMessageBox.Apply | QMessageBox.Retry | QMessageBox.No)
		self.assertEqual(kwargs['button_texts'], {
			QMessageBox.Yes: 'Accept all',
			QMessageBox.Apply: 'Only error reports',
			QMessageBox.Retry: 'Only usage statistics',
			QMessageBox.No: 'No thanks',
		})

	def test_consent_is_asked_when_either_setting_is_missing(self):
		for error_reports, usage_metrics in ((True, None), (None, False)):
			with self.subTest(error_reports=error_reports, usage_metrics=usage_metrics):
				context = self._startup_context(
					first_run=False, error_reports=error_reports,
					usage_metrics=usage_metrics)

				DevelopmentApplicationContext.on_main_window_shown(context)

				context.main_window.show_alert.assert_called_once()

	def test_consent_is_not_asked_when_both_settings_exist(self):
		context = self._startup_context(
			first_run=False, error_reports=True, usage_metrics=False)

		DevelopmentApplicationContext.on_main_window_shown(context)

		context.main_window.show_alert.assert_not_called()
		context.main_window.show_status_message.assert_not_called()

	def test_demo_mode_does_not_show_startup_prompts(self):
		context = self._startup_context(first_run=False)
		context._demo_mode = True

		DevelopmentApplicationContext.on_main_window_shown(context)

		context.update_check_timer.start.assert_not_called()
		context.main_window.show_alert.assert_not_called()
		self.assertEqual(context.startup_status, StartupStatus(
			window_shown=True, demo_mode=True, update_check_scheduled=False))

	def test_normal_start_records_scheduled_update_check_and_visible_window(self):
		context = self._startup_context(first_run=True)

		DevelopmentApplicationContext.on_main_window_shown(context)

		self.assertEqual(context.startup_status, StartupStatus(
			window_shown=True, demo_mode=False, update_check_scheduled=True))

	def test_window_is_marked_shown_before_consent_alert(self):
		for demo_mode, asks_consent in ((False, False), (True, True)):
			with self.subTest(demo_mode=demo_mode):
				context = self._startup_context(first_run=False)
				context._demo_mode = demo_mode
				context._demo_asks_consent = asks_consent
				context.main_window.show_alert.side_effect = lambda *args, **kwargs: \
					self.assertTrue(context.startup_status.window_shown)

				DevelopmentApplicationContext.on_main_window_shown(context)

	def test_start_metrics_without_a_saved_choice_does_not_start_metrics(self):
		with TemporaryDirectory() as tmp_dir:
			context = SimpleNamespace(
				local_settings=Settings(join(tmp_dir, 'Settings.json')),
				metrics=MagicMock(),
			)

			DevelopmentApplicationContext._start_metrics(context)

		context.metrics.enable.assert_not_called()
		context.metrics.track.assert_not_called()

	@staticmethod
	def _startup_context(first_run, error_reports=None, usage_metrics=None):
		settings = MagicMock()
		settings.get.side_effect = lambda key, default=None: {
			'error_reports': error_reports,
			'usage_metrics': usage_metrics,
		}.get(key, default)
		context = SimpleNamespace(
			_demo_mode=False,
			_demo_asks_consent=False,
			startup_status=StartupStatus(),
			main_window=MagicMock(),
			update_check_timer=MagicMock(),
			theme_controller=MagicMock(spec=ThemeController),
			theme_colors={'window_bg': '#2b2b2b'},
			theme_watcher=MagicMock(spec=ThemeWatcher),
			session_manager=SimpleNamespace(is_first_run=first_run),
			plugin_support=SimpleNamespace(get_panes=lambda: [MagicMock()]),
			tutorial_factory=lambda pane: MagicMock(),
			tour_controller=MagicMock(),
			local_settings=settings,
			metrics=MagicMock(),
		)
		context._ask_error_report_consent = lambda: \
			DevelopmentApplicationContext._ask_error_report_consent(context)
		return context
