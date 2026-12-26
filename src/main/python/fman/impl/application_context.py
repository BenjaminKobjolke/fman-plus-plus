from fbs_runtime import application_context as fbs_appctxt, PUBLIC_SETTINGS
from fbs_runtime.application_context import cached_property
from fbs_runtime.application_context.PyQt5 import ApplicationContext
from fbs_runtime.excepthook import StderrExceptionHandler
from fbs_runtime.platform import is_mac, is_windows
from fman import APP_NAME, PLATFORM, DATA_DIRECTORY, Window
from fman.impl.controller import Controller
from fman.impl.console_log import get_console_log, install_stream_capture
from fman.impl.font_database import FontDatabase
from fman.impl.hang_log import HangLog
from fman.impl.metrics import Metrics, NullBackend, ApiBackend, \
	AsynchronousMetrics, LoggingBackend
from fman.impl.model.icon_provider import GnomeFileIconProvider, \
	GnomeNotAvailable, IconProvider, ThemeIconColors
from fman.impl.model.shell_icons import ShellIconProvider
from fman.impl.model.icon_set import load_icon_set
from fman.impl.nonexistent_shortcut_handler import NonexistentShortcutHandler
from fman.impl.plugins import PluginSupport, CommandCallback, PluginFactory
from fman.impl.plugins.builtin import BuiltinPlugin, NullFileSystem
from fman.impl.plugins.command_registry import PaneCommandRegistry, \
	ApplicationCommandRegistry
from fman.impl.plugins.config import Config
from fman.impl.plugins.context_menu import ContextMenuProvider
from fman.impl.plugins.discover import find_plugin_dirs
from fman.impl.plugins.collision import remove_plugin_copy
from fman.impl.plugins.error import PluginErrorHandler
from fman.impl.app_error_report import AppErrorReporter, ERROR_REPORTS_SETTING
from fman.impl.ui_command_error_fixture import start_development_fixture
from fman.impl.plugins.key_bindings import KeyBindings
from fman.impl.plugins.mother_fs import MotherFileSystem
from fman.impl.scroll_margin_setting import load_scroll_margin
from fman.impl.viewers import ViewerRegistry
from fman.impl.session import SessionManager, SINGLE_PANE_ARG
from fman.impl.scripting.actions import ScriptingActions
from fman.impl.startup_status import StartupStatus
from fman.impl.scripting.automation import AutomationActions
from fman.impl.scripting.config import ScriptingApiConfig
from fman.impl.scripting.control import ScriptingApiControl
from fman.impl.scripting.link_capture import LinkCapture
from fman.impl.scripting.server import ScriptingServer
from fman.impl.single_instance import SingleInstance, server_name_for, \
	open_paths_in_running_instance, NEW_INSTANCE_ARG, take_flag
from fman.impl.theme import Theme
from fman.impl.theme_controller import ThemeController
from fman.impl.theme_watcher import ThemeWatcher
from fman.impl.glass import tint_alpha
from fman.impl.language import LanguageSettings
from fman.impl.window_chrome import WindowChrome
from fman.impl.themes import DEFAULT_THEME, FILE_ICON_FG, FOLDER_ICON_FG, \
	THEME_SETTING, \
	build_main_window_palette, build_palette, \
	build_progress_bar_palette, build_tokens, list_themes, load_theme
from fman.impl.onboarding import TourController
from fman.impl.onboarding.cleanup_guide import CleanupGuide
from fman.impl.onboarding.tutorial import Tutorial
from fman.impl.usage_helper import UsageHelper
from fman.impl.update_check import UpdateCheckTimer
from fman.impl.util.path import make_absolute
from fman.impl.util.qt import connect_once
from fman.impl.util.settings import Settings
from fman.impl.quicksearch_width import QuicksearchWidth
from fman.impl.view import ProxyStyle
from fman.impl.view.header_sort_arrow import SORT_ARROW_SETTING, SortArrowPosition
from fman.impl.widgets import MainWindow, Application
from fman.localization_keys import METRICS_CONSENT, CONSENT_ACCEPT_ALL, \
	CONSENT_ERROR_REPORTS, CONSENT_USAGE_METRICS, CONSENT_NO_THANKS, \
	ERROR_REPORTS_ON, ERROR_REPORTS_OFF, USAGE_METRICS_ON, USAGE_METRICS_OFF
from os import makedirs, getcwd
from os.path import dirname, join
from PyQt5.QtCore import QUrl, QTimer
from PyQt5.QtGui import QColor, QDesktopServices
from PyQt5.QtWidgets import QStyleFactory, QFileIconProvider, QMessageBox

import fman
from fman import links
import json
import logging
import os
import sys

def get_application_context():
	return fbs_appctxt.get_application_context(
		DevelopmentApplicationContext, FrozenApplicationContext
	)

class DevelopmentApplicationContext(ApplicationContext):
	def __init__(self):
		super().__init__()
		self._main_window = None
		self._demo_mode = False
		self._demo_asks_consent = False
	def run(self):
		self.init_logging()
		self._prepare_child_environment()
		self._start_hidden = False
		self._explorer_replacement_message = None
		self._single_pane = take_flag(sys.argv, SINGLE_PANE_ARG)
		new_instance = take_flag(sys.argv, NEW_INSTANCE_ARG)
		if PLATFORM == 'Windows':
			from fman.impl.autostart import TRAY_ARG, apply
			from fman.impl.explorer_replacement import (
				apply as apply_explorer_replacement, fix_shell_arg)
			from fman.impl.taskbar_grouping import apply as apply_taskbar_grouping
			sys.argv[1:] = [fix_shell_arg(a) for a in sys.argv[1:]]
			self._start_hidden = TRAY_ARG in sys.argv
			sys.argv[:] = [arg for arg in sys.argv if arg != TRAY_ARG]
			apply(self.local_settings)
			self._explorer_replacement_message = \
				apply_explorer_replacement(self.local_settings)
			apply_taskbar_grouping(self.local_settings)
		if '--automation-demo' in sys.argv:
			return self._run_demo()
		# A second listener would steal forwarded launches from the primary.
		if self.single_instance_enabled and not new_instance:
			# Touch self.app first: QLocalSocket needs a QApplication instance.
			_ = self.app
			abs_paths = [
				a if '://' in a else make_absolute(a, getcwd())
				for a in sys.argv[1:]
			]
			if self.single_instance.try_forward(abs_paths, self._single_pane):
				if self._explorer_replacement_message:
					QMessageBox.information(
						None, APP_NAME, self._explorer_replacement_message)
				return 0
			self.single_instance.start_listening()
		self._start_metrics()
		from fman import _write_theme_guide
		_write_theme_guide(self)
		self._load_plugins()
		self._start_scripting_api()
		self.session_manager.show_main_window(
			self.window, hidden=self._start_hidden,
			single_pane=self._single_pane)
		if self._explorer_replacement_message:
			self.window.show_status_message(
				self._explorer_replacement_message, timeout_secs=10)
		_ = self.global_hotkey
		self.hang_log.start()
		return self.app.exec_()
	def _prepare_child_environment(self):
		if PLATFORM == 'Windows' and getattr(sys, 'frozen', False):
			# QApplication must load Qt before the bundle search state is removed.
			_ = self.app
			from fman.impl.util.frozen_environment import prepare_frozen_environment
			prepare_frozen_environment(sys._MEIPASS)
	def _start_scripting_api(self):
		if ScriptingApiConfig.from_settings(self.local_settings).enabled:
			try:
				self.scripting_control.start()
			except OSError:
				# The control logged the bind failure; fman remains usable.
				pass
	@cached_property
	def hang_log(self):
		return HangLog(self._get_local_data_file('Hangs.log'))
	def _run_demo(self):
		# Play a scripted demo for the automated-application-screenshots tool
		# (see fman.impl.demo). Bypasses single-instance + onboarding so the
		# recording is a clean, deterministic run.
		log = logging.getLogger(__name__)
		try:
			from automated_screenshot_connector import DemoClient, \
				localize_script, parse_demo_args
			from fman.impl.demo import DemoPlayer
			from fman.impl.demo_scripts import DEMO_OPACITY, demo_ids, \
				get_script
			from fman.impl.demo_scripts_launch import (
				CONSENT_DEMO_IDS, LISTENING_DEMO_IDS,
			)
		except ImportError:
			log.error(
				'Demo mode needs the automated-screenshot-connector. Install '
				'it with: uv sync --group demos'
			)
			return 1
		options, leftover = parse_demo_args(sys.argv[1:])
		# Built here rather than looked up, because the themes demo's steps
		# depend on which themes are installed. Before _load_plugins, so an
		# unknown id still fails in a second.
		script = get_script(options.demo, list_themes(self.bundled_theme_dirs))
		if script is None:
			log.error(
				'Unknown demo id %s (available: %s)', options.demo, demo_ids()
			)
			return 2
		# session.py reads sys.argv[1:] raw to open pane paths, so strip the
		# --automation-demo* flags and leave only the folder arguments.
		sys.argv[1:] = leftover
		self._demo_mode = True
		self._demo_asks_consent = options.demo in CONSENT_DEMO_IDS
		from fman import _write_theme_guide
		_write_theme_guide(self)
		self._load_plugins()
		self._start_scripting_api()
		if options.demo in LISTENING_DEMO_IDS:
			# Demo 18 films forwarded launches into this process.
			self.single_instance.start_listening()
		self.session_manager.show_main_window(self.window)
		# A recording must not inherit the recordist's window opacity, nor
		# whatever a previous take left in the demo profile: every chapter
		# starts at the same known value, and the overview's opacity chapter
		# is written against it.
		self.main_window.set_opacity(DEMO_OPACITY)
		if options.demo_width is not None and options.demo_height is not None:
			# show_main_window may maximize (settings-less run) or restore old
			# geometry; the recording needs the size the tool asked for.
			self.main_window.showNormal()
			self.main_window.resize(options.demo_width, options.demo_height)
			# So a take does not depend on where the recordist last left the
			# window. Same method the Center window command runs.
			self.main_window.center_on_screen()
		script = localize_script(script, dict(options.demo_texts))
		client = DemoClient(options.demo_port)
		player = DemoPlayer(
			self.main_window, client, script, int(self.main_window.winId()),
			AutomationActions(self.main_window, self.plugin_support),
			plugin_support=self.plugin_support,
			tutorial_factory=self.tutorial_factory,
			system_context_menu_setting=getattr(
				self.system_context_menu, 'setting', None),
			command_callback=self.command_callback,
		)
		player.start()
		return self.app.exec_()
	@cached_property
	def single_instance_enabled(self):
		return self.local_settings.get('single_instance', True)
	@cached_property
	def single_instance(self):
		return SingleInstance(
			server_name_for(DATA_DIRECTORY), self._on_single_instance_message
		)
	def _on_single_instance_message(self, abs_paths, single_pane):
		# Runs on the Qt main thread via QLocalServer.newConnection.
		open_paths_in_running_instance(
			self.main_window, self.plugin_support, self.session_manager,
			abs_paths, single_pane
		)
	def init_logging(self):
		install_stream_capture(get_console_log())
		logging.basicConfig()
	def _start_metrics(self):
		if self.local_settings.get('usage_metrics', False) is not True:
			return
		self.metrics.enable(callback=self._on_metrics_initialised)
		self.metrics.track('StartedFman')
	def _on_metrics_initialised(self):
		# Overwritten by FrozenApplicationContext below.
		pass
	def _load_plugins(self):
		fman.FMAN_VERSION = self.fman_version
		plugin_dirs = find_plugin_dirs(
			self.get_resource('Plugins'),
			join(DATA_DIRECTORY, 'Plugins', 'Third-party'),
			join(DATA_DIRECTORY, 'Plugins', 'User')
		)
		settings_plugin = plugin_dirs[-1]
		makedirs(settings_plugin, exist_ok=True)
		# Ensure main_window is instantiated before plugin_support, or else
		# plugin_support gets instantiated twice:
		_ = self.main_window
		for plugin_dir in plugin_dirs:
			self.plugin_support.load_plugin(plugin_dir)
		self.theme.enable_updates()
	@property
	def fman_version(self):
		return PUBLIC_SETTINGS['version']
	def on_main_window_shown(self):
		self.startup_status.demo_mode = self._demo_mode
		if is_windows():
			from fman.impl.virtual_file_drop import install_drop_hook
			install_drop_hook(int(self.main_window.winId()))
			# No white flash when the window is restored (upstream #739):
			from fman.impl.window_class_brush import \
				set_window_class_background
			set_window_class_background(
				int(self.main_window.winId()),
				QColor(self.theme_colors['window_bg'])
			)
		if self._demo_mode:
			self.startup_status.window_shown = True
			# Only the usage-consent demo films this question.
			if self._demo_asks_consent:
				self._ask_error_report_consent()
			return
		self.theme_watcher.watch(self.theme_controller.get_theme())
		self.update_check_timer.start()
		self.startup_status.update_check_scheduled = True
		self.startup_status.window_shown = True
		if self.session_manager.is_first_run:
			pane = self.plugin_support.get_panes()[0]
			tutorial = self.tutorial_factory(pane)
			self.tour_controller.start(tutorial)
		else:
			self._ask_error_report_consent()
	def _ask_error_report_consent(self):
		if (
			self.local_settings.get(ERROR_REPORTS_SETTING, None) is not None
			and self.local_settings.get('usage_metrics', None) is not None
		):
			return
		result = self.main_window.show_alert(
			fman.translate(METRICS_CONSENT),
			buttons=(QMessageBox.Yes | QMessageBox.Apply |
				QMessageBox.Retry | QMessageBox.No),
			default_button=QMessageBox.Yes,
			button_texts={
				QMessageBox.Yes: fman.translate(CONSENT_ACCEPT_ALL),
				QMessageBox.Apply: fman.translate(CONSENT_ERROR_REPORTS),
				QMessageBox.Retry: fman.translate(CONSENT_USAGE_METRICS),
				QMessageBox.No: fman.translate(CONSENT_NO_THANKS),
			}
		)
		choices = {
			QMessageBox.Yes: (True, True),
			QMessageBox.Apply: (True, False),
			QMessageBox.Retry: (False, True),
			QMessageBox.No: (False, False),
		}
		error_reports, usage_metrics = choices.get(result, (False, False))
		self.local_settings[ERROR_REPORTS_SETTING] = error_reports
		self.local_settings['usage_metrics'] = usage_metrics
		self.local_settings.flush()
		if usage_metrics:
			self.metrics.enable()
		else:
			self.metrics.disable()
		error_reports_message = fman.translate(
			ERROR_REPORTS_ON if error_reports else ERROR_REPORTS_OFF)
		usage_metrics_message = fman.translate(
			USAGE_METRICS_ON if usage_metrics else USAGE_METRICS_OFF)
		self.main_window.show_status_message(
			error_reports_message + ' ' + usage_metrics_message)
	def on_main_window_close(self):
		listener = self.__dict__.get('_shell_change_listener')
		if listener is not None:
			listener.close()
		self.session_manager.on_close(self.main_window)
	def on_quit(self):
		# cached_property keeps values outside __dict__; reading it would create them.
		hotkey = self.__dict__.get('_global_hotkey')
		if hotkey is not None:
			hotkey.unregister()
		self.scripting_control.stop()
		self.config.on_quit()
		metrics = self.__dict__.get('_metrics')
		if metrics is not None:
			metrics.flush(timeout=3)
		if self.metrics_logging_enabled:
			log_dir = dirname(self._get_metrics_json_path())
			log_file_path = join(log_dir, 'Metrics.log')
			self.metrics_backend.write_logs(log_file_path)
	@cached_property
	def app(self):
		# Locale-dependent application and widget text must be ready before Qt
		# creates the first window or palette.
		_ = self.selected_language
		result = Application([sys.argv[0]])
		result.setOrganizationName('fman.io')
		result.setOrganizationDomain('fman.io')
		result.setApplicationName('fman')
		result.setApplicationDisplayName(APP_NAME)
		result.setStyle(self.style)
		result.setPalette(self.palette)
		result.aboutToQuit.connect(self.on_quit)
		# We need to instantiate this somewhere. So why not here:
		_ = self.mac_clipboard_fix
		return result
	@cached_property
	def mac_clipboard_fix(self):
		if is_mac():
			from fman.impl.mac_clipboard_fix import MacClipboardFix
			return MacClipboardFix()
	@cached_property
	def command_callback(self):
		return CommandCallback(self.metrics)
	@cached_property
	def exception_handlers(self):
		return [self.plugin_error_handler, StderrExceptionHandler()]
	@property
	def main_window(self):
		if self._main_window is None:
			self._main_window = MainWindow(
				self.app, self.help_menu_actions, self.theme,
				self.progress_bar_palette, self.mother_fs, NullFileSystem.scheme
			)
			# Resolve the cyclic dependency main_window <-> controller
			self._main_window.set_controller(self.controller)
			self._main_window.setWindowTitle(self._get_main_window_title())
			self._main_window.setPalette(self.main_window_palette)
			# The saved icon size: MainWindow starts at None (Qt's
			# own 16px) and is only told otherwise by set_icon_size(...) and
			# set_theme(...), neither of which runs at startup. Without this
			# the size would last the session but not survive a restart.
			self._main_window.set_file_list_icon_size(
				self.theme_controller.get_icon_size()
			)
			# Likewise the theme's background images. The window has no
			# panes yet - the session opens them - so this only stores
			# them; add_pane is what hands each pane its own.
			self._main_window.set_backgrounds(
				self.theme_controller.get_backgrounds()
			)
			self._main_window.set_quicksearch_width(
				QuicksearchWidth(self.local_settings)
			)
			self._main_window.set_scroll_margin(
				load_scroll_margin(self.local_settings)
			)
			# Before show() for the same reason as the opacity below, and a
			# stronger one: setWindowFlags on a visible window recreates the
			# native one - see fman.impl.window_chrome.
			self.window_chrome.apply(self._main_window)
			# After the title bar above, which affects glass on platforms that
			# use a frameless window, and before show(): Qt reads translucency
			# and keeps the opacity until the native window is created, so the
			# window never flashes opaque the way a post-show hook would make it. Glass
			# first, because the window shows the opacity as 1.0 under it.
			self._main_window.set_glass(self.theme_controller.get_glass())
			self._main_window.set_opacity(
				self.theme_controller.get_opacity()
			)
			connect_once(self._main_window.shown, self.on_main_window_shown)
			connect_once(
				self._main_window.shown,
				lambda: self.plugin_error_handler.on_main_window_shown(
					self.main_window
				)
			)
			self._main_window.closed.connect(self.on_main_window_close)
			self.app.set_main_window(self._main_window)
			if PLATFORM == 'Windows':
				from fman.impl.build_shutdown import BuildShutdownFilter
				from fman.impl.model.icon_provider import overlay_icons_enabled
				from fman.impl.shell_change_notices import ShellChangeListener
				from fman.impl.windows_environment import refresh_environment
				# Kept on self: Qt does not own the filter, so Python's
				# garbage collector would otherwise delete it.
				self._build_shutdown_filter = BuildShutdownFilter(
					self._main_window, self.app.exit
				)
				self.app.installNativeEventFilter(self._build_shutdown_filter)
				# Capture registry-owned names at startup so later broadcasts can
				# remove values deleted from the registry.
				refresh_environment()
				self._shell_change_listener = ShellChangeListener(
					self._main_window, overlay_icons_enabled,
					environment_changed=refresh_environment
				)
		return self._main_window
	def _get_main_window_title(self):
		return APP_NAME
	@cached_property
	def help_menu_actions(self):
		if is_mac():
			def app_command(name):
				return lambda _: \
					self.plugin_support.run_application_command(name)
			def directory_pane_command(name):
				def result(_):
					active_pane = self.plugin_support.get_active_pane()
					if active_pane:
						active_pane.run_command(name)
				return result
			return [
				('Keyboard shortcuts', 'F1', app_command('help')),
				(
					'Command Palette', 'Ctrl+Shift+P',
					directory_pane_command('command_palette')
				),
				('Tutorial', '', directory_pane_command('tutorial'))
			]
		else:
			return []
	@cached_property
	def font_database(self):
		return FontDatabase()
	@cached_property
	def key_bindings(self):
		return KeyBindings()
	@cached_property
	def builtin_plugin(self):
		return BuiltinPlugin(
			self.tour_controller, self.tutorial_factory,
			self.cleanupguide_factory, self.window_chrome,
			self.scripting_control,
			self.tray,
			self.plugin_error_handler,
			self.application_command_registry, self.pane_command_registry,
			self.key_bindings, self.mother_fs, self.viewer_registry,
			self.window, local_settings=self.local_settings,
			metrics=self.metrics,
			# A getter: the hotkey must be created after the main window.
			get_global_hotkey=lambda: self.global_hotkey,
			system_context_menu=self.system_context_menu
		)
	@cached_property
	def tray(self):
		if PLATFORM != 'Windows':
			return None
		from fman.impl.tray import Tray
		return Tray(self.app, self.main_window, self.local_settings)
	@cached_property
	def global_hotkey(self):
		if PLATFORM != 'Windows':
			return None
		from fman.impl.global_hotkey import GlobalHotkey, SETTING
		self._global_hotkey = hotkey = GlobalHotkey(
			self._on_global_hotkey,
			lambda message: self.main_window.show_status_message(message)
		)
		self.app.installNativeEventFilter(hotkey)
		hotkey.register(self.local_settings.get(SETTING, ''))
		return hotkey
	def _on_global_hotkey(self):
		if self.main_window.isActiveWindow():
			# WindowStateChange lets Tray hide it only when that setting is on.
			self.main_window.showMinimized()
		else:
			self.tray.show()
	@cached_property
	def viewer_registry(self):
		return ViewerRegistry()
	@cached_property
	def window_chrome(self):
		return WindowChrome(self.local_settings)
	@cached_property
	def scripting_control(self):
		return ScriptingApiControl(
			self.local_settings,
			self._get_local_data_file('ScriptingApiToken.txt'),
			lambda config, token: ScriptingServer(
				config, token,
				ScriptingActions(
					self.plugin_support, self.main_window, self.startup_status,
					self.theme_controller.get_theme),
				AutomationActions(self.main_window, self.plugin_support),
				LinkCapture(self.main_window),
			),
		)
	@cached_property
	def startup_status(self):
		return StartupStatus()
	@cached_property
	def mother_fs(self):
		# Resolve the cyclic dependency MotherFileSystem <-> IconProvider:
		result = MotherFileSystem(
			None, Settings(join(
				DATA_DIRECTORY, 'Plugins', 'User', 'Settings',
				'Column Settings.json'
			))
		)
		result._icon_provider = self._get_icon_provider(result)
		return result
	@cached_property
	def icon_provider(self):
		# The one MotherFileSystem was wired to - see mother_fs, which
		# resolves the cycle between the two. ThemeController swaps its icon
		# set from here when the theme or the user's choice changes.
		return self.mother_fs._icon_provider
	def _get_icon_provider(self, fs):
		try:
			qt_icon_provider = GnomeFileIconProvider()
		except GnomeNotAvailable:
			qt_icon_provider = ShellIconProvider() if PLATFORM == 'Windows' \
				else QFileIconProvider()
		icons_dir = self._get_local_data_file('Cache', 'Icons')
		makedirs(icons_dir, exist_ok=True)
		overlay_source = None
		if PLATFORM == 'Windows':
			from fman.impl.model.shell_overlays import ShellOverlays
			overlay_source = ShellOverlays()
		return IconProvider(
			qt_icon_provider, fs, icons_dir,
			load_icon_set(self.theme_controller.get_icon_set(), self.icon_dirs),
			self.theme_controller.get_icon_color(), overlay_source=overlay_source,
			theme_icon_colors=ThemeIconColors(
				file_color=self.theme_colors[FILE_ICON_FG],
				folder_color=self.theme_colors[FOLDER_ICON_FG]
			)
		)
	@cached_property
	def config(self):
		return Config(PLATFORM)
	@cached_property
	def tour_controller(self):
		return TourController()
	@cached_property
	def tutorial_factory(self):
		return lambda pane, is_first_run=None: Tutorial(
			self.session_manager.is_first_run if is_first_run is None else is_first_run,
			self.main_window, pane, self.app,
			self.command_callback, self.metrics
		)
	@cached_property
	def cleanupguide_factory(self):
		return lambda pane: CleanupGuide(
			self.main_window, pane, self.app, self.command_callback,
			self.metrics
		)
	@cached_property
	def plugin_support(self):
		return PluginSupport(
			self.plugin_factory, self.application_command_registry,
			self.key_bindings, self.context_menu_provider, self.config,
			self.builtin_plugin
		)
	@cached_property
	def update_check_timer(self):
		return UpdateCheckTimer(self.plugin_support, QTimer(self.app))
	@cached_property
	def plugin_factory(self):
		return PluginFactory(
			self.config, self.theme, self.font_database,
			self.plugin_error_handler, self.application_command_registry,
			self.pane_command_registry, self.key_bindings,
			self.context_menu_provider, self.mother_fs, self.viewer_registry,
			self.window
		)
	@cached_property
	def application_command_registry(self):
		return ApplicationCommandRegistry(
			self.window, self.plugin_error_handler, self.command_callback
		)
	@cached_property
	def pane_command_registry(self):
		return PaneCommandRegistry(
			self.plugin_error_handler, self.command_callback
		)
	@cached_property
	def context_menu_provider(self):
		return ContextMenuProvider(
			self.pane_command_registry, self.application_command_registry,
			self.key_bindings
		)
	@cached_property
	def plugin_error_handler(self):
		return PluginErrorHandler(
			self.app, get_console_log(), self._open_console_from_error,
			self._get_local_data_file('Errors.log'), self.app_error_reporter,
			lambda plugin_dir: remove_plugin_copy(self.plugin_support, plugin_dir)
		)
	@cached_property
	def app_error_reporter(self):
		return start_development_fixture(
			DATA_DIRECTORY, self.local_settings, self.fman_version, self.app
		)
	def _open_console_from_error(self):
		if 'show_console' not in self.pane_command_registry.get_commands():
			log_path = self._get_local_data_file('Errors.log')
			QDesktopServices.openUrl(QUrl.fromLocalFile(log_path))
			return
		pane = self.plugin_support.get_active_pane()
		if pane is None:
			pane = self.main_window.get_panes()[0]
		pane.run_command('show_console')
	@cached_property
	def controller(self):
		return Controller(
			self.plugin_support, self.nonexistent_shortcut_handler,
			self.usage_helper, self.metrics, self.plugin_error_handler,
			getattr(self.system_context_menu, 'presenter', None)
		)
	@cached_property
	def system_context_menu(self):
		if PLATFORM != 'Windows':
			return None
		from fman.impl.system_context_menu import composition
		result = composition.SystemContextMenu(
			self.main_window, self.plugin_error_handler.report, self.app.exit,
			self.local_settings
		)
		self.app.aboutToQuit.connect(result.close)
		return result
	@cached_property
	def nonexistent_shortcut_handler(self):
		settings = Settings(self._get_local_data_file('Dialogs.json'))
		return NonexistentShortcutHandler(
			self.main_window, settings, self.metrics
		)
	@cached_property
	def usage_helper(self):
		return UsageHelper(self.session_manager.is_first_run)
	@cached_property
	def metrics(self):
		json_path = self._get_metrics_json_path()
		metrics = Metrics(
			json_path, self.metrics_backend, PLATFORM, self.fman_version
		)
		self._metrics = AsynchronousMetrics(metrics)
		return self._metrics
	def _get_metrics_json_path(self):
		return self._get_local_data_file('Metrics.json')
	@cached_property
	def metrics_logging_enabled(self):
		return self._read_metrics_logging_enabled()
	def _read_metrics_logging_enabled(self):
		json_path = self._get_metrics_json_path()
		try:
			with open(json_path, 'r') as f:
				data = json.load(f)
		except (FileNotFoundError, ValueError):
			return False
		else:
			try:
				return data.get('logging_enabled', False)
			except AttributeError:
				return False
	@cached_property
	def metrics_backend(self):
		backend = NullBackend()
		if self.metrics_logging_enabled:
			backend = LoggingBackend(backend)
		return backend
	@cached_property
	def local_settings(self):
		# Not Core Settings.json: the palette below is built when the
		# QApplication is created, long before any plugin (and thus
		# fman.load_json) exists. One shared instance, so that flushing the
		# theme cannot drop another setting read from the same file.
		return Settings(self._get_local_data_file('Settings.json'))
	@property
	def language_settings(self):
		return LanguageSettings(
			self.local_settings,
			join(self.get_resource('Plugins'), 'Core', 'Translations')
		)
	@cached_property
	def selected_language(self):
		return self.language_settings.initialize()
	def get_language_override(self):
		return self.language_settings.get_override()
	def get_languages(self):
		return self.language_settings.get_languages()
	def set_language(self, locale):
		self.language_settings.set_language(locale)
	@cached_property
	def bundled_theme_dirs(self):
		# Separate from theme_dirs because the themes demo records *these*
		# only: run_fman_demo.bat mirrors the recordist's own Themes folder
		# into the demo profile (so their custom theme resolves), and a
		# private theme must not end up in the README's themes GIF.
		try:
			return [self.get_resource('Themes')]
		except FileNotFoundError:
			return []
	@cached_property
	def theme_dirs(self):
		return self.bundled_theme_dirs + [self.user_theme_dir]
	@cached_property
	def user_theme_dir(self):
		# Where the theme commands write: it is last in theme_dirs, so a file
		# here shadows a bundled theme of the same name.
		return join(DATA_DIRECTORY, 'Themes')
	@cached_property
	def icon_dirs(self):
		# Same shape and same "later dirs win" rule as theme_dirs, so a user
		# icon set shadows a bundled one of the same name. There is no
		# bundled-only variant: the demos do not switch icon sets, which is
		# the only reason bundled_theme_dirs exists separately.
		try:
			bundled = [self.get_resource('Icons')]
		except FileNotFoundError:
			bundled = []
		return bundled + [join(DATA_DIRECTORY, 'Icons')]
	@cached_property
	def theme_colors(self):
		return load_theme(
			self.local_settings.get(THEME_SETTING, DEFAULT_THEME),
			self.theme_dirs
		)
	@cached_property
	def theme_tokens(self):
		# The colors plus the font family, which is a stylesheet token but
		# not a color. Read through theme_controller so the user's own
		# font wins over the theme's at startup too, not only after a
		# switch.
		return build_tokens(
			self.theme_colors, self.theme_controller.get_font(),
			tint_alpha(self.theme_controller.get_glass())
		)
	@cached_property
	def theme_controller(self):
		return ThemeController(self)
	@cached_property
	def theme_watcher(self):
		return ThemeWatcher(self)
	@cached_property
	def palette(self):
		return build_palette(self.theme_colors)
	@cached_property
	def main_window_palette(self):
		return build_main_window_palette(self.theme_colors)
	@cached_property
	def progress_bar_palette(self):
		return build_progress_bar_palette(self.theme_colors)
	@cached_property
	def session_manager(self):
		settings = Settings(self._get_local_data_file('Session.json'))
		return SessionManager(
			settings, self.mother_fs, self.plugin_error_handler,
			self.fman_version
		)
	@cached_property
	def theme(self):
		qss_files = [self.get_resource('styles.qss')]
		try:
			os_styles = self.get_resource('os_styles.qss')
		except FileNotFoundError:
			pass
		else:
			qss_files.append(os_styles)
		return Theme(self.app, qss_files, self.theme_tokens)
	@cached_property
	def style(self):
		base_style = None
		base_style_name = os.environ.get('QT_QPA_PLATFORMTHEME')
		if base_style_name:
			base_style = QStyleFactory.create(base_style_name)
		if not base_style:
			base_style = QStyleFactory.create('Fusion')
		return ProxyStyle(
			base_style,
			SortArrowPosition.from_setting(
				self.local_settings.get(SORT_ARROW_SETTING, None)
			)
		)
	@cached_property
	def window(self):
		return Window(self.main_window, self.pane_command_registry)
	def _get_local_data_file(self, *rel_path):
		return join(DATA_DIRECTORY, 'Local', *rel_path)

class FrozenApplicationContext(DevelopmentApplicationContext):
	@cached_property
	def metrics_backend(self):
		backend = ApiBackend(
			links.FMAN_API.rstrip('/') + '/api/v1/metrics/events',
			PLATFORM, self.fman_version
		)
		if self.metrics_logging_enabled:
			backend = LoggingBackend(backend)
		return backend
	@cached_property
	def app_error_reporter(self):
		return AppErrorReporter(
			links.FMAN_API, self.fman_version, self.local_settings
		)
	def init_logging(self):
		install_stream_capture(get_console_log())
		logging.basicConfig(level=logging.CRITICAL)
		logging.getLogger('fman.impl.demo_native_dialogs').setLevel(logging.INFO)
		logging.getLogger(AppErrorReporter.__module__).setLevel(logging.ERROR)
	def on_main_window_shown(self):
		if PLATFORM == 'Linux':
			"""
			PyInstaller sets LD_LIBRARY_PATH to /opt/fman. Processes we spawn,
			be it via Popen(...) or QDesktopServices.openUrl(...), inherit this
			value. This leads to problems, especially when the app we launch is
			based on Qt. The reason is that the OS then attempts to load our
			libraries, which are most likely incompatible with those of the app.
			An example where this happens is VLC, which errors out with 'This
			application failed to start because it could not find or load the Qt
			platform plugin "xcb"'. Plugin developers have also encountered this
			unexpected behaviour when trying to launch apps.

			To fix the problem, we restore LD_LIBRARY_PATH to its original value
			here. According to the docs [1], PyInstaller stores this value in a
			separate environment variable.

			A drawback of unsetting the environment variable here is that
			libraries from PyInstaller's search path cannot be loaded after this
			method was called. In other words, we assume that all required
			libraries have been loaded once we reach here. This assumption may
			turn out to be wrong in the future.

			[1]: http://pyinstaller.readthedocs.io/en/stable/runtime-information.html#ld-library-path-libpath-considerations
			"""
			lp_orig = os.environ.pop('LD_LIBRARY_PATH_ORIG', None)
			if lp_orig is not None:
				os.environ['LD_LIBRARY_PATH'] = lp_orig
			else:
				os.environ.pop('LD_LIBRARY_PATH', None)
		# Keep the existing shown-time cleanup for platforms that do not use the
		# early Windows frozen startup hook.
		for name in tuple(os.environ):
			if name.startswith('QT_'):
				del os.environ[name]
		if PLATFORM == 'Windows':
			# PyInstaller's bootloader calls SetDllDirectory(...\_internal), and
			# processes we spawn inherit it. They then load our DLLs (eg.
			# VCRUNTIME140.dll) instead of their own, which also keeps
			# target\fman locked so the next build cannot replace it. Restore
			# the default search order, under the same assumption as above.
			# PyInstaller and PyQt5 also prepend the bundle to PATH, which let the
			# Android emulator load opengl32sw.dll from target\fman.
			from fman.impl.util.frozen_environment import prepare_frozen_environment
			prepare_frozen_environment(sys._MEIPASS)
		super().on_main_window_shown()
