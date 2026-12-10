"""
Live reload of the active theme: while fman runs, saving the active theme's
file re-applies it at once. A file that cannot be read keeps the last good
look and says why in the status bar. ThemeController.set_theme points this
at each theme it applies. See docs/THEMES.md.
"""
from fman.impl.theme_files import read_theme_file, theme_file_path
from fman.impl.util.qt.thread import run_in_main_thread
from PyQt5.QtCore import QFileSystemWatcher, QTimer
from os.path import exists

# Editors save in several steps (truncate, write, rename); wait for the last.
_DEBOUNCE_MS = 300
_RELOADED = "Theme '%s' reloaded."
_RELOADED_SECS = 3
_NOT_RELOADED = "Theme '%s' not reloaded: %s"
_NOT_RELOADED_SECS = 10

class ThemeWatcher:

	def __init__(self, app_context):
		self._ctxt = app_context
		self._name = None
		self._path = None
		# Created on the first watch(), in the main thread, so that _reload
		# can be tested without Qt objects.
		self._watcher = None
		self._timer = None

	def watch(self, theme_name):
		self._name = theme_name
		path = theme_file_path(theme_name, self._ctxt.theme_dirs)
		# _reload calls set_theme, which calls this again with the same path.
		if path != self._path:
			self._path = path
			self._watch_path(path)

	@run_in_main_thread
	def _watch_path(self, path):
		if self._watcher is None:
			self._watcher = QFileSystemWatcher()
			self._watcher.fileChanged.connect(self._on_file_changed)
			self._timer = QTimer()
			self._timer.setSingleShot(True)
			self._timer.setInterval(_DEBOUNCE_MS)
			self._timer.timeout.connect(self._reload)
		watched = self._watcher.files()
		if watched:
			self._watcher.removePaths(watched)
		if path is not None:
			self._watcher.addPath(path)

	def _on_file_changed(self, _path):
		self._rewatch()
		self._timer.start()

	def _rewatch(self):
		# An atomic save (write a temp file, rename it over the original)
		# drops the path from Qt's watch list; add it back so later saves
		# keep firing.
		path = self._path
		if path is not None and exists(path) and path not in self._watcher.files():
			self._watcher.addPath(path)

	def _reload(self):
		if self._watcher is not None:
			# The file may only have reappeared after the change event.
			self._rewatch()
		main_window = self._ctxt.main_window
		name = self._name
		error = read_theme_file(self._path).error
		if error is not None:
			main_window.show_status_message(
				_NOT_RELOADED % (name, error), _NOT_RELOADED_SECS
			)
			return
		self._ctxt.theme_controller.set_theme(name)
		# Icons are images the panes hold, so a new icon set or color needs
		# them reloaded - the same as Core's "Select theme" does.
		for pane in self._ctxt.plugin_support.get_panes():
			pane.reload()
		main_window.show_status_message(_RELOADED % name, _RELOADED_SECS)
