from fman.impl.application_context import DevelopmentApplicationContext
from fman.impl.controller import Controller
from fman.impl.metrics import AsynchronousMetrics
from fman.impl.plugins import PluginSupport
from fman.impl.plugins.builtin import BuiltinPlugin
from fman.impl.plugins.command_registry import ApplicationCommandRegistry, \
	PaneCommandRegistry
from fman.impl.plugins.context_menu import ContextMenuProvider
from fman.impl.plugins.error import PluginErrorHandler
from fman.impl.plugins.key_bindings import KeyBindings
from fman.impl.system_context_menu.active_actions import ActiveActions
from fman.impl.system_context_menu.composition import SystemContextMenu
from fman.impl.system_context_menu.presenter import ContextMenuPresenter
from fman.impl.system_context_menu.recovery import HelperSupervisor
from fman.impl.system_context_menu.settings import SETTING, \
	SystemContextMenuSetting
from fman.impl.usage_helper import UsageHelper
from fman.impl.util.settings import Settings
from fman.impl.view import FileListView
from fman_unittest.impl.model.test_model import ExecutorTestCase
from PyQt5.QtCore import QPoint
from PyQt5.QtGui import QContextMenuEvent
from subprocess import run
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

import os
import sys

URL = 'file://C:/dir/a'


class ControllerContextMenuTest(TestCase):
	def setUp(self):
		self.plugin_support = MagicMock(spec=PluginSupport)
		self.usage_helper = MagicMock(spec=UsageHelper)
		self.usage_helper.on_context_menu.return_value = False
		self.metrics = MagicMock(spec=AsynchronousMetrics, past_events=[])
		self.presenter = MagicMock(spec=ContextMenuPresenter)
		self.view = MagicMock(spec=FileListView)
		self.event = QContextMenuEvent(QContextMenuEvent.Mouse, QPoint())
		self.pane_widget = MagicMock()
		self.pane = MagicMock()

	def test_presenter_gets_the_entries_and_the_source_view(self):
		self.assertIs(
			self.presenter.present.return_value, self._request_menu()
		)
		self.presenter.present.assert_called_once_with(
			self.plugin_support.get_context_menu.return_value, self.view,
			self.event, URL, 7
		)
		self.plugin_support.get_context_menu.assert_called_once_with(
			self.pane, URL
		)
		self.metrics.track.assert_called_once_with(
			'OpenedContextMenu', {'via': 'Mouse'}
		)

	def test_suppressed_menu_reaches_neither_plugins_nor_windows(self):
		self.usage_helper.on_context_menu.return_value = True
		self.assertEqual([], self._request_menu())
		self.metrics.track.assert_called_once()
		self.plugin_support.get_context_menu.assert_not_called()
		self.presenter.present.assert_not_called()

	def test_without_a_presenter_the_entries_are_unchanged(self):
		self.presenter = None
		self.assertIs(
			self.plugin_support.get_context_menu.return_value,
			self._request_menu()
		)

	def _request_menu(self):
		controller = Controller(
			self.plugin_support, MagicMock(), self.usage_helper, self.metrics,
			MagicMock(), self.presenter
		)
		controller._panes[self.pane_widget] = self.pane
		return controller.on_context_menu(
			self.pane_widget, self.event, URL, self.view, 7
		)


class ProviderEntriesTest(TestCase):
	def test_json_is_sanitized_and_its_callbacks_reach_the_presenter(self):
		pane_commands = MagicMock(spec=PaneCommandRegistry)
		pane_commands.get_commands.return_value = {'cut', 'copy'}
		app_commands = MagicMock(spec=ApplicationCommandRegistry)
		app_commands.get_commands.return_value = set()
		key_bindings = MagicMock(spec=KeyBindings)
		key_bindings.get_sanitized_bindings.return_value = [
			{'command': 'cut', 'keys': ['Ctrl+X']}
		]
		provider = ContextMenuProvider(
			pane_commands, app_commands, key_bindings
		)
		errors = provider.load(
			[
				{'command': 'cut', 'caption': 'Cut', 'id': 'a'},
				{'command': 'missing', 'caption': 'Missing'},
				{'command': 'copy', 'caption': 'Copy', 'id': 'b'}
			], 'File Context Menu.json', ContextMenuProvider.FILE_CONTEXT
		)
		self.assertEqual(1, len(errors))
		pane = MagicMock()
		pane.get_commands.return_value = {'cut', 'copy'}
		cut, separator, copy = provider.get_context_menu(pane, URL)
		self.assertEqual(('Cut', 'Ctrl+X'), cut[:2])
		self.assertEqual(('-', '', None), separator)
		copy[2]()
		pane_commands.execute_command.assert_called_once_with(
			'copy', {}, pane, URL
		)


class ApplicationContextTest(TestCase):
	def test_windows_menu_exists_only_on_windows(self):
		context = SimpleNamespace(
			main_window=MagicMock(), app=MagicMock(), local_settings={},
			plugin_error_handler=MagicMock(spec=PluginErrorHandler)
		)
		create = DevelopmentApplicationContext.system_context_menu \
			.fget.__wrapped__
		with patch('fman.impl.application_context.PLATFORM', 'Mac'):
			self.assertIsNone(create(context))
		with patch('fman.impl.application_context.PLATFORM', 'Windows'), patch(
			'fman.impl.system_context_menu.composition.SystemContextMenu',
			spec=SystemContextMenu
		) as system_context_menu:
			menu = create(context)
		window, report_error, quit_, settings = \
			system_context_menu.call_args.args
		self.assertIs(context.main_window, window)
		self.assertEqual(context.plugin_error_handler.report, report_error)
		self.assertIs(context.app.exit, quit_)
		self.assertIs(context.local_settings, settings)
		context.app.aboutToQuit.connect.assert_called_once_with(menu.close)


	def test_other_platforms_import_no_windows_code(self):
		run([sys.executable, '-c', _IMPORT_LIKE_OTHER_PLATFORMS], check=True,
			env={**os.environ, 'PYTHONPATH': os.pathsep.join(sys.path)})


_IMPORT_LIKE_OTHER_PLATFORMS = '''
import sys
import fman.main
import fman.impl.application_context
package = 'fman.impl.system_context_menu'
loaded = [name for name in sys.modules if name.startswith(package + '.')]
assert not loaded, loaded
'''


class SettingTest(TestCase):
	def test_menu_is_off_until_the_setting_is_toggled(self):
		directory = self.enterContext(TemporaryDirectory())
		settings = Settings(os.path.join(directory, 'Settings.json'))
		composition = 'fman.impl.system_context_menu.composition.'
		with patch(
			composition + 'HelperSupervisor', autospec=HelperSupervisor
		) as supervisor, \
			patch(composition + 'ContextMenuPresenter') as presenter, \
			patch(composition + 'QuitGuard'):
			menu = SystemContextMenu(
				MagicMock(), MagicMock(), MagicMock(), settings
			)
		is_enabled = presenter.call_args.args[2]
		self.assertFalse(is_enabled())
		menu.setting.toggle()
		self.assertTrue(is_enabled())
		self.assertIs(True, settings.get(SETTING, None))
		menu.setting.toggle()
		self.assertFalse(is_enabled())
		supervisor.return_value.cancel_menus.assert_called_once_with()


class CommandsTest(ExecutorTestCase):
	def test_stop_is_offered_only_while_an_action_runs(self):
		actions = MagicMock(spec=ActiveActions, is_any_running=False)
		command = self._get_commands(
			SimpleNamespace(active_actions=actions)
		)['StopWindowsActions'](MagicMock())
		self.assertFalse(command.is_visible())
		actions.is_any_running = True
		self.assertTrue(command.is_visible())
		command()
		actions.offer_to_stop.assert_called_once_with()

	def test_toggle_shows_the_new_status(self):
		setting = MagicMock(spec=SystemContextMenuSetting)
		command_class = self._get_commands(
			SimpleNamespace(setting=setting)
		)['ToggleWindowsSystemContextMenu']
		self.assertEqual(
			('Toggle Windows system context menu',), command_class.aliases
		)
		window = MagicMock()
		command_class(window)()
		setting.toggle.assert_called_once_with()
		window._widget.show_status_message.assert_called_once_with(
			setting.toggle.return_value
		)

	def test_commands_do_not_exist_elsewhere(self):
		commands = self._get_commands(None)
		self.assertNotIn('StopWindowsActions', commands)
		self.assertNotIn('ToggleWindowsSystemContextMenu', commands)

	def _get_commands(self, system_context_menu):
		registered = []
		with patch.object(
			BuiltinPlugin, '_register_application_command',
			lambda _, command: registered.append(command)
		):
			BuiltinPlugin(
				None, None, None, MagicMock(), MagicMock(), None,
				*(MagicMock() for _ in range(7)),
				system_context_menu=system_context_menu
			)
		return {command.__name__: command for command in registered}
