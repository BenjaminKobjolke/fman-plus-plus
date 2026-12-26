from fman import DirectoryPaneCommand, DirectoryPaneListener, \
	ApplicationCommand, Viewer
from fman.fs import FileSystem, Column
from fman.impl.font_database import FontError
from fman.impl.incognito import ON_INCOGNITO_CHANGED
from fman.impl.plugins.collision import COLLISION_HEADLINE, \
	removable_plugin_dir
from fman.localization import register_plugin_catalog, \
	unregister_plugin_catalog
from fman.impl.util import listdir_absolute
from glob import escape, glob
from importlib.machinery import SourceFileLoader
from inspect import getmro
from json import JSONDecodeError
from os.path import join, isdir, basename, isfile
from threading import Thread

import inspect
import json
import re
import sys

class Plugin:
	def __init__(
		self, error_handler, appcmd_registry, panecmd_registry, key_bindings,
		mother_fs, viewer_registry, window
	):
		self._error_handler = error_handler
		self._appcmd_registry = appcmd_registry
		self._panecmd_registry = panecmd_registry
		self._key_bindings = key_bindings
		self._mother_fs = mother_fs
		self._viewer_registry = viewer_registry
		self._window = window
		self._directory_pane_listeners = []
		self.application_command_names = set()
		self.pane_command_names = set()
	@property
	def name(self):
		raise NotImplementedError()
	def on_pane_added(self, pane):
		for listener_class in self._directory_pane_listeners:
			pane._add_listener(
				self._instantiate_listener(listener_class, pane)
			)
	def _register_application_command(self, cls):
		name = _get_command_name(cls)
		self._appcmd_registry.register_command(name, cls)
		self._key_bindings.register_command(name)
		self.application_command_names.add(name)
	def _unregister_application_command(self, cls):
		name = _get_command_name(cls)
		self._key_bindings.unregister_command(name)
		self._appcmd_registry.unregister_command(name)
		self.application_command_names.discard(name)
	def _register_directory_pane_command(self, cls):
		name = _get_command_name(cls)
		self._panecmd_registry.register_command(name, cls)
		self._key_bindings.register_command(name)
		self.pane_command_names.add(name)
	def _unregister_directory_pane_command(self, cls):
		name = _get_command_name(cls)
		self._panecmd_registry.unregister_command(name)
		self._key_bindings.unregister_command(name)
		self.pane_command_names.discard(name)
	def _register_directory_pane_listener(self, cls):
		self._directory_pane_listeners.append(cls)
	def _unregister_directory_pane_listener(self, cls):
		self._directory_pane_listeners.remove(cls)
	def _register_file_system(self, cls):
		instance = self._instantiate_file_system(cls)
		if instance:
			self._mother_fs.add_child(cls.scheme, instance)
	def _unregister_file_system(self, cls):
		self._mother_fs.remove_child(cls.scheme)
	def _register_column(self, cls):
		instance = self._instantiate_column(cls)
		if instance:
			self._mother_fs.register_column(cls.get_qualified_name(), instance)
	def _unregister_column(self, cls):
		self._mother_fs.unregister_column(cls.get_qualified_name())
	def _register_viewer(self, cls):
		instance = self._instantiate_viewer(cls)
		if instance:
			self._viewer_registry.register(instance)
	def _unregister_viewer(self, cls):
		self._viewer_registry.unregister(cls.name)
	def _instantiate_listener(self, listener_class, *args, **kwargs):
		try:
			listener = listener_class(*args, **kwargs)
		except Exception:
			self._error_handler.report(
				'Could not instantiate listener %r.' % listener_class.__name__
			)
			listener = DirectoryPaneListener(*args, **kwargs)
		return ListenerWrapper(listener, self._error_handler)
	def _instantiate_file_system(self, fs_cls):
		try:
			instance = fs_cls()
		except Exception:
			self._error_handler.report(
				'Could not instantiate file system %r.' % fs_cls.__name__
			)
		else:
			return FileSystemWrapper(
				instance, self._mother_fs, self._error_handler
			)
	def _instantiate_viewer(self, viewer_cls):
		if not viewer_cls.name:
			# Without a name it cannot be unregistered on unload, and its
			# per-viewer settings would collide with every other unnamed one.
			self._error_handler.report(
				'Viewer %r does not set a name.' % viewer_cls.__name__, exc=False
			)
			return
		try:
			instance = viewer_cls()
		except Exception:
			self._error_handler.report(
				'Could not instantiate viewer %r.' % viewer_cls.__name__
			)
		else:
			return ViewerWrapper(instance, self._error_handler)
	def _instantiate_column(self, col_cls):
		try:
			instance = col_cls()
		except Exception:
			self._error_handler.report(
				'Could not instantiate Column %r.' % col_cls.__name__
			)
		else:
			return ColumnWrapper(instance, self._error_handler)
	def __str__(self):
		return '<%s %r>' % (self.__class__.__name__, self.name)

def _get_command_name(command_class):
	try:
		command_class = command_class.__name__
	except AttributeError:
		assert isinstance(command_class, str)
	return re.sub(r'([a-z])([A-Z])', r'\1_\2', command_class).lower()

class ExternalPlugin(Plugin):
	def __init__(
		self, path, config, theme, font_database, context_menu_provider,
		*super_args
	):
		super().__init__(*super_args)
		self._path = path
		self._config = config
		self._theme = theme
		self._font_database = font_database
		self._context_menu_provider = context_menu_provider
		self._unload_actions = []
	@property
	def name(self):
		return basename(self._path)
	def load(self):
		try:
			self._load()
		except Exception:
			self._error_handler.report('Plugin %r failed to load.' % self.name)
			return False
		return True
	def _load(self):
		if register_plugin_catalog(self.name, self._path):
			self._add_unload_action(unregister_plugin_catalog, self.name)
		self._register_plugin_dir()
		self._load_config()
		# Recursive so a plugin can group its fonts (and their licences)
		# in a directory instead of scattering .ttf files beside its code
		# - which is what the Core plugin's Fonts/<Family>/ does.
		for font in glob(join(escape(self._path), '**', '*.ttf'), recursive=True):
			self._load_font(font)
		for css_file in self._config.locate('Theme.css', self._path):
			try:
				self._load_css_file(css_file)
			except FileNotFoundError:
				pass
		self._extend_sys_path()
		self._load_classes()
		self._load_key_bindings()
		self._load_context_menu()
	def _register_plugin_dir(self):
		self._error_handler.add_dir(self._path)
		self._add_unload_action(self._error_handler.remove_dir, self._path)
	def _load_config(self):
		self._config.add_dir(self._path)
		self._add_unload_action(self._config.remove_dir, self._path)
	def _load_font(self, font):
		try:
			self._font_database.load(font)
		except FontError:
			self._error_handler.report('Could not load font ' + font)
		else:
			self._add_unload_action(self._font_database.unload, font)
	def _load_css_file(self, css_file):
		self._theme.load(css_file)
		self._add_unload_action(self._theme.unload, css_file)
	def _extend_sys_path(self):
		sys.path.append(self._path)
		self._add_unload_action(sys.path.remove, self._path)
	def _load_classes(self):
		for package in self._load_packages():
			for cls in self._iterate_classes(package):
				superclasses = getmro(cls)[1:]
				if ApplicationCommand in superclasses:
					register = self._register_application_command
					unregister = self._unregister_application_command
				elif DirectoryPaneCommand in superclasses:
					register = self._register_directory_pane_command
					unregister = self._unregister_directory_pane_command
				elif DirectoryPaneListener in superclasses:
					register = self._register_directory_pane_listener
					unregister = self._unregister_directory_pane_listener
				elif FileSystem in superclasses:
					register = self._register_file_system
					unregister = self._unregister_file_system
				elif Column in superclasses:
					register = self._register_column
					unregister = self._unregister_column
				elif Viewer in superclasses:
					register = self._register_viewer
					unregister = self._unregister_viewer
				else:
					continue
				register(cls)
				self._add_unload_action(unregister, cls)
			self._add_unload_action(self._unregister_package, package)
	def _load_key_bindings(self):
		self._configure_component_from_json(
			self._key_bindings, 'Key Bindings.json'
		)
	def _load_context_menu(self):
		provider = self._context_menu_provider
		for fname, context in (
			('File Context Menu.json', provider.FILE_CONTEXT),
			('Folder Context Menu.json', provider.FOLDER_CONTEXT)
		):
			self._configure_component_from_json(provider, fname, fname, context)
	def _configure_component_from_json(self, component, json_name, *args):
		for json_file in self._config.locate(json_name, self._path):
			try:
				with open(json_file, 'r') as f:
					config = json.load(f)
			except FileNotFoundError:
				pass
			except JSONDecodeError as e:
				self._error_handler.report(
					'Could not load %s: %s' % (json_name, e.args[0]), exc=False
				)
			except Exception:
				self._error_handler.report('Could not load %s.' % json_name)
			else:
				errors = component.load(config, *args)
				self._add_unload_action(component.unload, config, *args)
				for error in errors:
					self._error_handler.report(error)
					break
	def _add_unload_action(self, f, *args, **kwargs):
		self._unload_actions.append((f, args, kwargs))
	def unload(self):
		for f, args, kwargs in reversed(self._unload_actions):
			f(*args, **kwargs)
		self._unload_actions = []
	def _load_packages(self):
		for dir_ in [d for d in listdir_absolute(self._path) if isdir(d)]:
			init = join(dir_, '__init__.py')
			if isfile(init):
				package_name = basename(dir_)
				self._report_if_package_name_taken(package_name, init)
				loader = SourceFileLoader(package_name, init)
				yield loader.load_module()
	def _report_if_package_name_taken(self, package_name, init_file):
		# Package names are global (sys.modules), so the same plugin installed
		# twice - eg. under Third-party/ and User/ - silently shadows itself:
		# whichever loads last wins, and the user only sees that their edits
		# to one copy have no effect. Say so instead.
		try:
			other = sys.modules[package_name]
		except KeyError:
			return
		other_file = getattr(other, '__file__', None)
		other_dir = removable_plugin_dir(other_file)
		# Checked for this plugin too: shipped plugins live outside the
		# user's Plugins folder and must not be offered for removal.
		own_dir = removable_plugin_dir(init_file)
		if other_dir and own_dir:
			self._error_handler.report_plugin_collision(
				package_name, [other_dir, own_dir]
			)
			return
		paths = '%s\n%s' % (other_file or '(built-in)', init_file)
		self._error_handler.report(
			'%s\n\n%s\n\nOnly the second one is used. Please remove one of them.'
			% (COLLISION_HEADLINE % package_name, paths), exc=False
		)
	def _unregister_package(self, package):
		# pop(), not del: two plugins can ship a package of the same name
		# (eg. the same plugin installed both under Third-party/ and User/).
		# The second load overwrites the first one's sys.modules entry, so
		# only the first unload finds it. Remove submodules too, or imports
		# during 'Reload plugins' would reuse the old module objects.
		package_name = package.__name__
		for module_name in list(sys.modules):
			if module_name == package_name or module_name.startswith(
				package_name + '.'
			):
				sys.modules.pop(module_name, None)
	def _iterate_classes(self, module):
		for cls in [getattr(module, name) for name in dir(module)]:
			if inspect.isclass(cls):
				yield cls

def get_command_class_name(command_name):
	return ''.join(part.title() for part in command_name.split('_'))

class Wrapper:
	def __init__(self, wrapped, type_name, error_handler):
		self._wrapped = wrapped
		self._type_name = type_name
		self._error_handler = error_handler
	def unwrap(self):
		return self._wrapped
	@property
	def _class_name(self):
		return self._wrapped.__class__.__name__
	def _report_exceptions(self, exclude=None):
		message = '%s %r raised error.' % (self._type_name, self._class_name)
		return ReportExceptions(self._error_handler, message, exclude)

class ReportExceptions:
	def __init__(self, error_handler, message, exclude=None):
		if exclude is None:
			exclude = set()
		if not isinstance(exclude, set):
			# Consider ReportExceptions(..., exclude=StopIteration,): At first
			# sight, this looks fine. But it isn't! In this case, exclude is not
			# a tuple, but equal to just StopIteration. The above would have
			# to be written as ..., exclude=(StopIteration,). To avoid falling
			# into this trap, we require `exclude` to be a set:
			raise ValueError('exclude must be a set')
		self.exception = None
		self._exclude = exclude
		self._error_handler = error_handler
		self._message = message
	def __enter__(self):
		return self
	def __exit__(self, exc_type, exc_val, exc_tb):
		if not exc_val:
			return
		self.exception = exc_val
		is_system_exit = isinstance(exc_val, SystemExit)
		if is_system_exit:
			exc_code = 0 if exc_val.code is None else exc_val.code
			self._error_handler.handle_system_exit(exc_code)
		for exclude_class in self._exclude:
			if isinstance(exc_val, exclude_class):
				break
		else:
			if not is_system_exit:
				self._error_handler.report(self._message, exc_val)
			return True

class ListenerWrapper(Wrapper):
	def __init__(self, listener, error_handler):
		super().__init__(listener, 'DirectoryPaneListener', error_handler)
	def on_activated(self):
		self._notify_listener('on_activated')
	def on_selection_changed(self):
		self._notify_listener('on_selection_changed')
	def on_doubleclicked(self, *args):
		self._notify_listener('on_doubleclicked', *args)
	def on_name_edited(self, *args):
		self._notify_listener('on_name_edited', *args)
	def on_path_changed(self):
		self._notify_listener('on_path_changed')
	def on_files_dropped(self, *args):
		with self._report_exceptions():
			return self._wrapped.on_files_dropped(*args)
	def on_command(self, command, args):
		with self._report_exceptions():
			return self._wrapped.on_command(command, args)
	def before_location_change(self, *args):
		with self._report_exceptions():
			return self._wrapped.before_location_change(*args)
	def on_location_bar_clicked(self, *args):
		self._notify_listener('on_location_bar_clicked', *args)
	def on_incognito_changed(self, enabled):
		self._notify_listener(ON_INCOGNITO_CHANGED, enabled)
	def _notify_listener(self, *args):
		Thread(
			target=self._notify_listener_in_thread, args=args, daemon=True
		).start()
	def _notify_listener_in_thread(self, event, *args):
		listener_method = getattr(self._wrapped, event)
		with self._report_exceptions():
			listener_method(*args)

class FileSystemWrapper(Wrapper):
	def __init__(self, file_system, mother_fs, error_handler):
		super().__init__(file_system, 'FileSystem', error_handler)
		self._mother_fs = mother_fs
	def get_default_columns(self, path):
		result_on_error = 'core.Name',
		with self._report_exceptions() as cm:
			result = self._wrapped.get_default_columns(path)
		if cm.exception:
			return result_on_error
		available_columns = self._mother_fs.get_registered_column_names()
		for col_name in result:
			if col_name not in available_columns:
				self._error_handler.report(
					"Error: %s.get_default_columns(...) returned a column "
					"that does not exist: %r. Should have been one of: %s." % (
						self._class_name, col_name,
						', '.join(map(repr, available_columns))
					)
				)
				return result_on_error
		return result
	def iterdir(self, path):
		try:
			iterdir = self._wrapped.iterdir
		except AttributeError:
			self._error_handler.report(
				"Error: FileSystem %r does not implement iterdir(...)." %
				self._class_name,
				exc=False
			)
		else:
			with self._report_exceptions(exclude={OSError}) as cm:
				result = iterdir(path)
			if cm.exception:
				return
			try:
				iterable = iter(result)
			except TypeError:
				self._error_handler.report(
					"Error: %s.iterdir(...) returned %r instead of an "
					"iterable such as ['a.txt', 'b.jpg']." %
					(self._class_name, result),
					exc=False
				)
			else:
				showed_error = False
				while True:
					try:
						with self._report_exceptions(
							exclude={FileNotFoundError, StopIteration}
						) as cm:
							item = next(iterable)
					except StopIteration:
						break
					else:
						if cm.exception:
							break
						if isinstance(item, str):
							yield item
						else:
							if not showed_error:
								self._error_handler.report(
									"Error: %s.iterdir(...) yielded %r instead "
									"of a string such as 'file.txt'." %
									(self._class_name, item), exc=False
								)
								showed_error = True
	def __getattr__(self, item):
		return getattr(self._wrapped, item)

class ViewerWrapper(Wrapper):
	def __init__(self, wrapped, error_handler):
		super().__init__(wrapped, 'Viewer', error_handler)
	def matches(self, url):
		# A viewer that throws is skipped, not fatal: one broken plugin must
		# not take "View file" down for every other viewer.
		with self._report_exceptions(exclude={FileNotFoundError}):
			return bool(self._wrapped.matches(url))
		return False
	def show(self, pane, url, focus_view=True):
		with self._report_exceptions():
			self._wrapped.show(pane, url, focus_view=focus_view)
	def __getattr__(self, item):
		return getattr(self._wrapped, item)

class ColumnWrapper(Wrapper):
	def __init__(self, wrapped, error_handler):
		super().__init__(wrapped, 'Column', error_handler)
	def get_str(self, url):
		with self._report_exceptions(exclude={FileNotFoundError}):
			return self._wrapped.get_str(url)
		return ''
	def get_sort_value(self, url, is_ascending):
		# We always return a tuple (error occurred, sort value) to ensure
		# comparisons can be performed even when errors occur and there is no
		# sort value.
		with self._report_exceptions(exclude={FileNotFoundError}):
			return False, self._wrapped.get_sort_value(url, is_ascending)
		return True, 0
	def get_mixed_sort_value(self, url, is_ascending):
		with self._report_exceptions(exclude={FileNotFoundError}):
			return False, self._wrapped.get_mixed_sort_value(url, is_ascending)
		return True, 0
	def __getattr__(self, item):
		return getattr(self._wrapped, item)
