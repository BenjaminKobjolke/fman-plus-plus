from fbs_runtime.application_context import is_frozen
from fbs_runtime.excepthook import ExceptionHandler
from fman.impl.app_error_report import AppErrorKind
from fman.impl.theme import ThemeError
from fman.impl.util import is_below_dir
from datetime import datetime
from os import makedirs
from os.path import dirname, basename
from threading import Lock
from traceback import StackSummary, extract_tb, TracebackException, \
	print_exception

import fman
from fman.impl.plugins.collision import collision_message, short_label, \
	suggest_removal, trash_name
from fman.localization_keys import ERROR_COPIED, ERROR_COPY, ERROR_DISMISS, \
	ERROR_OPEN_CONSOLE, ERROR_REPORT_SEND, ERROR_REPORT_SENT, \
	PLUGIN_COLLISION_KEEP_BOTH, PLUGIN_COLLISION_REMOVE, \
	PLUGIN_COLLISION_REMOVED
import sys
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QMessageBox
from fman.impl.console_log import get_console_log

_LOG_PATHS_INITIALIZED = set()
_LOG_LOCK = Lock()

class PluginErrorHandler(ExceptionHandler):
	def __init__(
		self, app, console_log=None, open_console=None, log_path=None,
		app_error_reporter=None, remove_plugin=None
	):
		self._app = app
		self._app_error_reporter = app_error_reporter
		self._console_log = console_log or get_console_log()
		self._open_console = open_console or (lambda: None)
		self._remove_plugin = remove_plugin or (lambda plugin_dir: None)
		self._log_path = log_path
		self._main_window = None
		self._pending_errors = []
		self._pending_collisions = []
		self._plugin_dirs = []
	def add_dir(self, plugin_dir):
		self._plugin_dirs.append(plugin_dir)
	def remove_dir(self, plugin_dir):
		self._plugin_dirs.remove(plugin_dir)
	def _create_app_report(self, exc, traceback):
		causing_plugin = self._get_plugin_causing_error(traceback)
		plugin = basename(causing_plugin) if causing_plugin else None
		is_plugin_error = plugin is not None and plugin != 'Core'
		report = None
		if self._app_error_reporter:
			kind = AppErrorKind.PLUGIN if is_plugin_error \
				else AppErrorKind.UNHANDLED
			report = self._app_error_reporter.create_report(
				exc, kind=kind, plugin=plugin if is_plugin_error else None
			)
			if self._app_error_reporter.is_enabled:
				self._app_error_reporter.send(report)
		return report, is_plugin_error, causing_plugin
	def handle(self, exc_type, exc_value, enriched_tb):
		report, is_plugin_error, causing_plugin = self._create_app_report(
			exc_value, enriched_tb
		)
		if is_plugin_error:
			self.report(
				'Plugin %r raised an error.' % basename(causing_plugin),
				exc_value, report
			)
			return True
		if self._app_error_reporter and not self._app_error_reporter.is_enabled:
			self.report('fman raised an error.', exc_value, report)
	def _get_plugin_causing_error(self, traceback):
		for frame in extract_tb(traceback):
			for plugin_dir in self._plugin_dirs:
				if is_below_dir(frame.filename, plugin_dir):
					return plugin_dir
	def report(self, message, exc=None, report=None):
		if exc is None:
			exc = sys.exc_info()[1]
		if report is None and exc is not None and exc is not False and \
				self._app_error_reporter:
			report, _, _ = self._create_app_report(exc, exc.__traceback__)
		traceback = ''
		if exc:
			if not is_frozen():
				# The steps further below only show a pruned stack trace. During
				# development, it's useful to retain the full trace in the terminal.
				stderr = getattr(sys.stderr, '_original', sys.__stderr__)
				if stderr is not None:
					print_exception(
						type(exc), exc, exc.__traceback__, file=stderr
					)
			traceback = self._get_plugin_traceback(exc)
		details = self._log(message, traceback)
		alert_text = message
		if traceback:
			alert_text += '\n\n' + traceback.rstrip().splitlines()[-1]
		if self._main_window:
			self._show_error_alert(alert_text, details, report)
		else:
			self._pending_errors.append((alert_text, details, report))
	def report_plugin_collision(self, package_name, plugin_dirs):
		suggested = suggest_removal(plugin_dirs)
		message = collision_message(package_name, plugin_dirs, suggested)
		self._log(message)
		# A plugin with several packages clashes once per package:
		if any(dirs == plugin_dirs for _, dirs, _ in self._pending_collisions):
			return
		self._pending_collisions.append((message, plugin_dirs, suggested))
		if self._main_window:
			# Not now: during Reload plugins, removing a plugin reloads all
			# plugins while the outer reload is still looping over them.
			QTimer.singleShot(0, self._ask_pending_collisions)
	def _ask_pending_collisions(self):
		while self._pending_collisions:
			self._ask_which_plugin_to_remove(*self._pending_collisions.pop(0))
	def _ask_which_plugin_to_remove(self, message, plugin_dirs, suggested):
		first = suggested or plugin_dirs[0]
		second = next(d for d in plugin_dirs if d != first)
		remove = fman.translate(PLUGIN_COLLISION_REMOVE)
		result = self._main_window.show_alert(
			message, buttons=QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
			default_button=QMessageBox.Yes if suggested else QMessageBox.Cancel,
			button_texts={
				QMessageBox.Yes: remove % short_label(first),
				QMessageBox.No: remove % short_label(second),
				QMessageBox.Cancel: fman.translate(PLUGIN_COLLISION_KEEP_BOTH),
			}
		)
		plugin_dir = {QMessageBox.Yes: first, QMessageBox.No: second}.get(result)
		if plugin_dir is None:
			return
		try:
			self._remove_plugin(plugin_dir)
		except OSError as e:
			self.report('Could not remove plugin %s.' % plugin_dir, e)
			return
		self._main_window.show_status_message(
			fman.translate(PLUGIN_COLLISION_REMOVED) % (plugin_dir, trash_name()),
			timeout_secs=5
		)
	def _log(self, message, traceback=''):
		details = message + ('\n\n' + traceback if traceback else '')
		self._console_log.append_error(message, traceback)
		self._write_error_log(details)
		return details
	def _write_error_log(self, details):
		if not self._log_path:
			return
		with _LOG_LOCK:
			try:
				log_dir = dirname(self._log_path)
				if log_dir:
					makedirs(log_dir, exist_ok=True)
				mode = 'a' if self._log_path in _LOG_PATHS_INITIALIZED else 'w'
				with open(self._log_path, mode, encoding='utf-8') as log_file:
					log_file.write(
						'[%s]\n%s\n\n' % (
							datetime.now().isoformat(timespec='seconds'), details
						)
					)
				_LOG_PATHS_INITIALIZED.add(self._log_path)
			except OSError:
				pass
	def _show_error_alert(self, headline, details, report=None):
		buttons = QMessageBox.Cancel | QMessageBox.Open | QMessageBox.Save
		button_texts = {
			QMessageBox.Cancel: fman.translate(ERROR_DISMISS),
			QMessageBox.Open: fman.translate(ERROR_OPEN_CONSOLE),
			QMessageBox.Save: fman.translate(ERROR_COPY),
		}
		if report is not None and self._app_error_reporter and \
				not self._app_error_reporter.is_enabled:
			buttons |= QMessageBox.Apply
			button_texts[QMessageBox.Apply] = fman.translate(ERROR_REPORT_SEND)
		result = self._main_window.show_alert(
			headline, buttons=buttons, default_button=QMessageBox.Cancel,
			button_texts=button_texts
		)
		if result == QMessageBox.Open:
			self._open_console()
		elif result == QMessageBox.Save:
			fman.clipboard.set_text(details)
			self._main_window.show_status_message(
				fman.translate(ERROR_COPIED), timeout_secs=3
			)
		elif result == QMessageBox.Apply:
			manual_report = dict(report)
			manual_report['kind'] = AppErrorKind.MANUAL
			if self._app_error_reporter.send(manual_report):
				self._main_window.show_status_message(
					fman.translate(ERROR_REPORT_SENT), timeout_secs=3
				)
	def handle_system_exit(self, code=0):
		self._app.exit(code)
	def on_main_window_shown(self, main_window):
		self._main_window = main_window
		if self._pending_errors:
			alert_text, details, report = self._pending_errors[0]
			self._show_error_alert(alert_text, details, report)
		self._ask_pending_collisions()
	def _get_plugin_traceback(self, exc):
		if isinstance(exc, ThemeError):
			return exc.description
		return format_traceback(exc, exclude_dirs=[dirname(fman.__file__)])

def format_traceback(exc, exclude_dirs):
	def tb_filter(tb):
		tb_file = extract_tb(tb)[0][0]
		for dir_ in exclude_dirs:
			if is_below_dir(tb_file, dir_):
				return False
		return True
	traceback_ = \
		TracebackExceptionWithTbFilter.from_exception(exc, tb_filter=tb_filter)
	return ''.join(traceback_.format())

class TracebackExceptionWithTbFilter(TracebackException):
	"""
	Copied and adapted from Python's `TracebackException`. Adds one
	additional constructor arg: `tb_filter`, a boolean predicate that determines
	which traceback entries should be included.
	"""
	@classmethod
	def from_exception(cls, exc, *args, **kwargs):
		return cls(type(exc), exc, exc.__traceback__, *args, **kwargs)
	def __init__(
		self, exc_type, exc_value, exc_traceback, *, limit=None,
		lookup_lines=True, capture_locals=False, _seen=None,
		tb_filter=None
	):
		if _seen is None:
			_seen = set()
		_seen.add(id(exc_value))
		# Let super handle all standard attributes (exc_type, _str,
		# exceptions, etc.) — some became read-only properties in Python 3.14.
		super().__init__(
			exc_type, exc_value, exc_traceback,
			limit=limit, lookup_lines=False,
			capture_locals=capture_locals
		)
		# Override cause/context with tb_filter-aware versions
		if (exc_value and exc_value.__cause__ is not None
			and id(exc_value.__cause__) not in _seen):
			self.__cause__ = TracebackExceptionWithTbFilter(
				type(exc_value.__cause__),
				exc_value.__cause__,
				exc_value.__cause__.__traceback__,
				limit=limit,
				lookup_lines=False,
				capture_locals=capture_locals,
				_seen=_seen,
				tb_filter=tb_filter
			)
		if (exc_value and exc_value.__context__ is not None
			and id(exc_value.__context__) not in _seen):
			self.__context__ = TracebackExceptionWithTbFilter(
				type(exc_value.__context__),
				exc_value.__context__,
				exc_value.__context__.__traceback__,
				limit=limit,
				lookup_lines=False,
				capture_locals=capture_locals,
				_seen=_seen,
				tb_filter=tb_filter
			)
		# Override stack with filtered version
		self.stack = StackSummary.extract(
			walk_tb_with_filtering(exc_traceback, tb_filter), limit=limit,
			lookup_lines=lookup_lines, capture_locals=capture_locals
		)
		if exc_value:
			context = self.__context__
			# Hide context when all its frames are hidden:
			self.__suppress_context__ = exc_value.__suppress_context__ or \
										(context and not context.stack.format())
		if lookup_lines:
			self._load_lines()

def walk_tb_with_filtering(tb, tb_filter=None):
	while tb is not None:
		if tb_filter is None or tb_filter(tb):
			yield tb.tb_frame, tb.tb_lineno
		tb = tb.tb_next
