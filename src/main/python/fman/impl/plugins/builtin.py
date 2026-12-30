from fman import ApplicationCommand, DirectoryPaneCommand, QuicksearchItem
import fman
from fman.fs import FileSystem, Column
from fman.impl import incognito
from fman.impl.app_error_report import ERROR_REPORTS_SETTING
from fman.impl.incognito import OFF_MESSAGE, ON_INCOGNITO_CHANGED, ON_MESSAGE
from fman.impl.pane_tabs import tab_settings
from fman.impl.plugins.plugin import Plugin
from fman.impl.running_command import get_running_command_title
from fman.impl.util import filenotfounderror
from fman.impl.util.qt.thread import run_in_main_thread
from fman.localization_keys import ERROR_REPORTS_ON, ERROR_REPORTS_OFF, \
	USAGE_METRICS_ON, USAGE_METRICS_OFF
from fbs_runtime.platform import is_mac, is_windows
from PyQt5.QtCore import Qt

NO_MINIMIZED_TOOL_WINDOWS = 'No minimized tool windows.'
NO_TOOL_WINDOW_TO_MINIMIZE = 'No tool window to minimize.'
TOOL_WINDOW_MESSAGE_TIMEOUT_SECONDS = 3

def toggle_start_with_windows(settings):
	# Keep winreg out of imports on platforms where tray commands are absent.
	from fman.impl.autostart import toggle
	return toggle(settings)

def set_global_hotkey(hotkey, settings, window):
	# Keep windll out of imports on platforms where tray commands are absent.
	from fman.impl.global_hotkey import set_global_hotkey
	set_global_hotkey(hotkey, settings, window)

def toggle_fman_in_path():
	# Keep winreg out of imports on platforms where tray commands are absent.
	from fman.impl.command_path import toggle
	return toggle()

def toggle_explorer_replacement(settings):
	# Keep winreg out of imports on platforms where tray commands are absent.
	from fman.impl.explorer_replacement import toggle
	return toggle(settings)

class BuiltinPlugin(Plugin):
	def __init__(
		self, tour_controller, tutorial_factory, cleanupguide_factory,
		window_chrome, scripting_control, tray, *super_args,
		local_settings=None, metrics=None, get_global_hotkey=None,
		system_context_menu=None
	):
		super().__init__(*super_args)

		# We need to define the command classes here so we get access to the
		# scoped variables tour_controller, *_factory, window_chrome and
		# scripting_control. Creating
		# a factory via lambda: ... would not work because fman's current
		# implementation of commands requires them to be actual classes, not
		# lambdas.

		class Tutorial(TourCommand):
			def __init__(self, pane):
				super().__init__(pane, tour_controller, tutorial_factory)

		class CleanupGuide(TourCommand):
			def __init__(self, pane):
				super().__init__(pane, tour_controller, cleanupguide_factory)

		class ToggleTitleBar(ApplicationCommand):
			aliases = ('Toggle title bar',)
			def __call__(self):
				window_chrome.toggle_title_bar(self.window._widget)

		class ShowTransferQueue(ApplicationCommand):
			aliases = ('Show transfer queue',)
			def __call__(self):
				self.window._widget.show_transfer_queue()

		class ToggleStatusBar(ApplicationCommand):
			aliases = ('Toggle status bar',)
			def __call__(self):
				window_chrome.toggle_status_bar(self.window._widget)

		class ToggleRightButtonSelection(ApplicationCommand):
			aliases = ('Toggle right-button selection',)
			def __call__(self):
				message = window_chrome.right_button_selection.toggle(
					self.window._widget)
				self.window._widget.show_status_message(message)

		class ToggleDragSelection(ApplicationCommand):
			aliases = ('Toggle drag selection',)
			def __call__(self):
				message = window_chrome.drag_selection.toggle(
					self.window._widget)
				self.window._widget.show_status_message(message)

		class ToggleClickablePath(ApplicationCommand):
			aliases = ('Toggle clickable path',)
			def __call__(self):
				message = window_chrome.clickable_path.toggle(
					self.window._widget)
				self.window._widget.show_status_message(message)

		class TogglePaneLocationBars(ApplicationCommand):
			aliases = ('Toggle pane location bars',)
			def __call__(self):
				message = window_chrome.pane_location_bars.toggle(
					self.window._widget)
				self.window._widget.show_status_message(message)

		class ResumeToolWindow(ApplicationCommand):
			aliases = ('Resume tool window',)
			def __call__(self):
				window = self.window._widget
				tool_windows = window.get_tool_windows()
				minimized = tool_windows.minimized()
				if not minimized:
					window.show_status_message(
						NO_MINIMIZED_TOOL_WINDOWS,
						TOOL_WINDOW_MESSAGE_TIMEOUT_SECONDS
					)
					return
				if len(minimized) == 1:
					tool_windows.restore(minimized[0][0])
					return
				def suggest(query):
					return [
						QuicksearchItem(dialog, title)
						for dialog, title in minimized
						if query.lower() in title.lower()
					]
				result = window.show_quicksearch(
					suggest, title=get_running_command_title())
				if result and result[1]:
					tool_windows.restore(result[1])

		class MinimizeToolWindow(ApplicationCommand):
			aliases = ('Minimize tool window',)
			def __call__(self):
				window = self.window._widget
				dialog = window.get_tool_windows().visible_minimizable()
				if dialog is None:
					window.show_status_message(
						NO_TOOL_WINDOW_TO_MINIMIZE,
						TOOL_WINDOW_MESSAGE_TIMEOUT_SECONDS
					)
					return
				dialog.minimize()

		class ToggleIncognito(ApplicationCommand):
			aliases = ('Toggle incognito mode',)
			def __call__(self):
				enabled = not incognito.is_incognito()
				panes = self.window.get_panes()
				if enabled:
					incognito.remember_pane_states([
						incognito.PaneState(
							pane.get_path(), pane.get_file_under_cursor(),
							tab_settings(pane._widget.get_tabs(), pane.get_path()))
						for pane in panes
					])
				else:
					pane_states = incognito.get_pane_states()
				incognito.set_incognito(enabled)
				window = self.window._widget
				window.set_incognito_marker_visible(enabled)
				for pane in panes:
					pane._broadcast(ON_INCOGNITO_CHANGED, enabled)
				if not enabled:
					incognito.restore_pane_states(panes, pane_states)
				window.show_status_message(
					ON_MESSAGE if enabled else OFF_MESSAGE)

		class ToggleScriptingApi(ApplicationCommand):
			aliases = ('Toggle scripting API',)
			@run_in_main_thread
			def __call__(self):
				self.window._widget.show_status_message(
					scripting_control.toggle())

		class ToggleErrorReports(ApplicationCommand):
			aliases = ('Toggle error reports',)
			def __call__(self):
				enabled = not local_settings.get(ERROR_REPORTS_SETTING, False)
				local_settings[ERROR_REPORTS_SETTING] = enabled
				local_settings.flush()
				message_key = ERROR_REPORTS_ON if enabled else ERROR_REPORTS_OFF
				self.window._widget.show_status_message(
					fman.translate(message_key))

		class ToggleUsageMetrics(ApplicationCommand):
			aliases = ('Toggle usage statistics',)
			def __call__(self):
				enabled = not local_settings.get('usage_metrics', False)
				local_settings['usage_metrics'] = enabled
				local_settings.flush()
				if metrics is not None:
					if enabled:
						metrics.enable()
					else:
						metrics.disable()
				message_key = USAGE_METRICS_ON if enabled else USAGE_METRICS_OFF
				self.window._widget.show_status_message(
					fman.translate(message_key))

		class TogglePaneStatusLines(ApplicationCommand):
			aliases = ('Toggle pane status lines',)
			def __call__(self):
				window_chrome.pane_status.toggle_lines_visible(
					self.window._widget)

		class TogglePaneMessagesInStatusBar(ApplicationCommand):
			aliases = ('Toggle pane messages in status bar',)
			def __call__(self):
				window_chrome.pane_status.toggle_in_status_bar(
					self.window._widget)

		class ToggleFmanInPath(ApplicationCommand):
			aliases = ('Toggle fman command in PATH',)
			def is_visible(self):
				# Only Windows has it (docs/FMAN_IN_PATH.md).
				return is_windows()
			def __call__(self):
				self.window._widget.show_status_message(toggle_fman_in_path())

		if tray is not None:
			class MinimizeToTray(ApplicationCommand):
				aliases = ('Minimize to system tray',)
				def __call__(self):
					tray.hide()

			class ToggleMinimizeToTray(ApplicationCommand):
				aliases = ('Toggle minimize to tray',)
				def __call__(self):
					self.window._widget.show_status_message(
						tray.toggle_minimize_to_tray())

			class ToggleStartWithWindows(ApplicationCommand):
				aliases = ('Toggle start with Windows',)
				def __call__(self):
					self.window._widget.show_status_message(
						toggle_start_with_windows(tray.settings))

			class SetGlobalHotkey(ApplicationCommand):
				aliases = ('Set global hotkey',)
				def __call__(self):
					set_global_hotkey(
						get_global_hotkey(), tray.settings, self.window._widget)

		if system_context_menu is not None:
			class ToggleWindowsSystemContextMenu(ApplicationCommand):
				aliases = ('Toggle Windows system context menu',)
				@run_in_main_thread
				def __call__(self):
					self.window._widget.show_status_message(
						system_context_menu.setting.toggle())

			class StopWindowsActions(ApplicationCommand):
				aliases = ('Stop Windows actions',)
				@run_in_main_thread
				def is_visible(self):
					return system_context_menu.active_actions.is_any_running
				@run_in_main_thread
				def __call__(self):
					system_context_menu.active_actions.offer_to_stop()

		class ToggleExplorerReplacement(ApplicationCommand):
			aliases = ('Toggle Explorer replacement',)
			def __call__(self):
				self.window._widget.show_status_message(
					toggle_explorer_replacement(tray.settings))

		class ToggleMenuBar(ApplicationCommand):
			aliases = ('Toggle menu bar',)
			def __call__(self):
				window_chrome.toggle_menu_bar(self.window._widget)

		self._register_directory_pane_command(Tutorial)
		self._register_directory_pane_command(CleanupGuide)
		self._register_application_command(ToggleFullscreen)
		self._register_application_command(ToggleTitleBar)
		self._register_application_command(ShowTransferQueue)
		self._register_application_command(ToggleStatusBar)
		self._register_application_command(ToggleDragSelection)
		self._register_application_command(ToggleClickablePath)
		self._register_application_command(TogglePaneLocationBars)
		self._register_application_command(ToggleRightButtonSelection)
		self._register_application_command(ToggleIncognito)
		self._register_application_command(ResumeToolWindow)
		self._register_application_command(MinimizeToolWindow)
		self._register_application_command(ToggleScriptingApi)
		self._register_application_command(ToggleErrorReports)
		self._register_application_command(ToggleUsageMetrics)
		self._register_application_command(TogglePaneStatusLines)
		self._register_application_command(TogglePaneMessagesInStatusBar)
		self._register_application_command(ToggleFmanInPath)
		if tray is not None:
			self._register_application_command(MinimizeToTray)
			self._register_application_command(ToggleMinimizeToTray)
			self._register_application_command(ToggleStartWithWindows)
			self._register_application_command(SetGlobalHotkey)
			self._register_application_command(ToggleExplorerReplacement)
		if system_context_menu is not None:
			self._register_application_command(ToggleWindowsSystemContextMenu)
			self._register_application_command(StopWindowsActions)
		# Only Mac has a menu bar to toggle: MainWindow._init_help_menu builds
		# the Help menu from ApplicationContext.help_menu_actions, which is
		# empty everywhere else. Registering it off Mac would put a row in the
		# command palette that cannot do anything. ApplicationCommand has no
		# is_visible(), so gating the registration is the only way to hide it.
		if is_mac():
			self._register_application_command(ToggleMenuBar)
		self._register_file_system(NullFileSystem)
		self._register_column(NullColumn)
	@property
	def name(self):
		return 'Builtin'

class TourCommand(DirectoryPaneCommand):
	def __init__(self, pane, controller, tour_factory):
		super().__init__(pane)
		self._controller = controller
		self._tour_factory = tour_factory
	def __call__(self, step=0):
		self._controller.start(self._tour_factory(self.pane), step)

class ToggleFullscreen(ApplicationCommand):
	@run_in_main_thread
	def __call__(self):
		w = self.window._widget
		w.setWindowState(w.windowState() ^ Qt.WindowFullScreen)

class NullFileSystem(FileSystem):

	scheme = 'null://'

	def get_default_columns(self, path):
		return NullColumn.get_qualified_name(),
	def iterdir(self, path):
		return []
	def is_dir(self, existing_path):
		if not existing_path:
			return True
		raise filenotfounderror(self.scheme + existing_path)
	def exists(self, path):
		return not path

class NullColumn(Column):

	display_name = 'null'

	def get_str(self, url):
		return ''
	def get_sort_value(self, url, is_ascending):
		return None
