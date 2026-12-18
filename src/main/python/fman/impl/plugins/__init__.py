from typing import Optional

from fman.impl.plugins.plugin import ExternalPlugin
from fman.impl.plugins.key_bindings import (
	sanitize_key_bindings as sanitize_key_bindings
)

SETTINGS_PLUGIN_NAME = 'Settings'

class PluginSupport:
	def __init__(
		self, plugin_factory, appcmd_registry, key_bindings,
		context_menu_provider, config, builtin_plugin=None
	):
		self._plugin_factory = plugin_factory
		self._appcmd_registry = appcmd_registry
		self._key_bindings = key_bindings
		self._context_menu_provider = context_menu_provider
		self._config = config
		self._builtin_plugin = builtin_plugin
		self._external_plugins = {}
		self._panes = []
	def load_plugin(self, plugin_dir):
		plugin = self._plugin_factory(plugin_dir)
		success = plugin.load()
		if success:
			self._external_plugins[plugin_dir] = plugin
			# Give the plugin a chance to register DirectoryPaneCommands and
			# ...Listeners for existing panes:
			for pane in self._panes:
				plugin.on_pane_added(pane)
		return success
	def unload_plugin(self, plugin_path):
		try:
			plugin = self._external_plugins.pop(plugin_path)
		except KeyError:
			message = 'Plugin %r is not loaded.' % plugin_path
			raise ValueError(message) from None
		plugin.unload()
	def load_json(self, name, default=None, save_on_quit=False):
		return self._config.load_json(name, default, save_on_quit)
	def save_json(self, name, value=None):
		self._config.save_json(name, value)
	def get_sanitized_key_bindings(self):
		return self._key_bindings.get_sanitized_bindings()
	def register_pane(self, pane):
		for plugin in self._plugins:
			plugin.on_pane_added(pane)
		self._panes.append(pane)
	def unregister_pane(self, pane):
		self._panes.remove(pane)
	def get_panes(self):
		return self._panes
	def get_application_commands(self, visible_only=False):
		return self._appcmd_registry.get_commands(visible_only=visible_only)
	def get_application_command_aliases(self, command_name):
		return self._appcmd_registry.get_command_aliases(command_name)
	def get_command_plugin_dir(
		self, command_name: str, is_application_command: bool = False
	) -> Optional[str]:
		for plugin_dir, plugin in reversed(list(self._external_plugins.items())):
			names = plugin.application_command_names if is_application_command \
				else plugin.pane_command_names
			if command_name in names:
				return plugin_dir
		return None
	def run_application_command(self, name, args=None):
		if args is None:
			args = {}
		self._appcmd_registry.execute_command(name, args)
	def get_active_pane(self):
		for pane in self._panes:
			if pane._has_focus():
				return pane
	def get_context_menu(self, pane, file_under_mouse=None):
		return self._context_menu_provider.get_context_menu(
			pane, file_under_mouse
		)
	@property
	def _plugins(self):
		if self._builtin_plugin is not None:
			yield self._builtin_plugin
		yield from self._external_plugins.values()

class PluginFactory:
	def __init__(
		self, config, theme, font_database, error_handler, appcmd_registry,
		panecmd_registry, key_bindings, context_menu_provider, mother_fs,
		viewer_registry, window
	):
		self._config = config
		self._theme = theme
		self._font_database = font_database
		self._error_handler = error_handler
		self._appcmd_registry = appcmd_registry
		self._panecmd_registry = panecmd_registry
		self._key_bindings = key_bindings
		self._context_menu_provider = context_menu_provider
		self._mother_fs = mother_fs
		self._viewer_registry = viewer_registry
		self._window = window
	def __call__(self, plugin_dir):
		return ExternalPlugin(
			plugin_dir, self._config, self._theme, self._font_database,
			self._context_menu_provider, self._error_handler,
			self._appcmd_registry, self._panecmd_registry, self._key_bindings,
			self._mother_fs, self._viewer_registry, self._window
		)

class CommandCallback:
	def __init__(self, metrics):
		self._metrics = metrics
		self._listeners = []
	def add_listener(self, listener):
		self._listeners.append(listener)
	def remove_listener(self, listener):
		self._listeners.remove(listener)
	def before_command(self, name):
		self._metrics.track('RanCommand', {
			'command': name
		})
		for listener in self._listeners[:]:
			listener.before_command(name)
	def after_command(self, name):
		for listener in self._listeners[:]:
			listener.after_command(name)
