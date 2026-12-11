from base64 import b64encode, b64decode
from concurrent.futures import ThreadPoolExecutor
from fman import links
from fman.impl import incognito
from fman.impl.pane_tabs import ACTIVE_TAB_KEY, PaneTabs, TAB_NAMES_KEY, \
	TABS_KEY, TabState, tab_settings
from fman.impl.util.path import make_absolute
from fman.impl.util.url import get_existing_pardir
from fman.url import as_url, dirname, as_human_readable
from os import getcwd
from os.path import expanduser
from pathlib import Path
from threading import Thread

import concurrent
import logging
import sys

_LOG = logging.getLogger(__name__)
SINGLE_PANE_ARG = '--single-pane'

class SessionManager:

	DEFAULT_NUM_PANES = 2
	_MAIN_WINDOW_VERSION = 1

	def __init__(self, settings, fs, error_handler, fman_version):
		self.is_first_run = not settings
		self._settings = settings
		self._fs = fs
		self._error_handler = error_handler
		self._fman_version = fman_version
	def show_main_window(self, window, hidden=False, single_pane=False):
		main_window = window._widget
		self._restore_window_geometry(main_window)
		pane_infos = self._settings.get('panes', None)
		if not pane_infos:
			# We did not supply this default value in self._settings.get(...) to
			# handle the case where the pane infos in the settings are set but
			# empty. This can happen when there are bugs in fman that make it
			# start without any panes.
			pane_infos = [{}] * self.DEFAULT_NUM_PANES
		panes = [window.add_pane() for _ in range(len(pane_infos))]
		_apply_pane_visibility(panes, pane_infos, single_pane)
		self._show_startup_messages(main_window)
		is_first_run = not self._settings
		if not hidden:
			if is_first_run:
				main_window.showMaximized()
			else:
				# In this case, we assume that _restore_window_geometry restored the
				# window to its previous size/location. We don't want to overwrite
				# these, so call show() instead of showMaximized():
				main_window.show()
		thread_args = (panes, pane_infos, sys.argv[1:])
		Thread(target=self._init_panes, args=thread_args).start()
	def _restore_window_geometry(self, main_window):
		geometry_b64 = self._settings.get('window_geometry', None)
		if geometry_b64:
			main_window.restoreGeometry(_decode(geometry_b64))
		window_state_b64 = self._settings.get('window_state', None)
		if window_state_b64:
			main_window.restoreState(
				_decode(window_state_b64), self._MAIN_WINDOW_VERSION
			)
	def _show_startup_messages(self, main_window):
		previous_version = self._settings.get('fman_version', None)
		status_message = 'v%s ready.' % self._fman_version
		if previous_version and previous_version != self._fman_version:
			status_message = \
				('Updated to v%s. <a href="' + links.CHANGELOG + '">'
				 'Changelog</a>') % self._fman_version
		main_window.show_status_message(status_message, timeout_secs=5)
	def _get_startup_message(self):
		previous_version = self._settings.get('fman_version', None)
		if not previous_version or previous_version == self._fman_version:
			return 'v%s ready.' % self._fman_version
		return ('Updated to v%s. '
				'<a href="' + links.CHANGELOG + '">Changelog</a>') \
			   % self._fman_version
	def _init_panes(self, panes, pane_infos, paths_on_cmdline):
		with ThreadPoolExecutor(max_workers=len(panes)) as executor:
			futures = [
				executor.submit(self._init_pane, *args) for args in
				self._get_pane_args(panes, pane_infos, paths_on_cmdline)
			]
			for future in concurrent.futures.as_completed(futures):
				# Re-raise any exceptions:
				future.result()
	def _get_pane_args(self, panes, pane_infos, paths_on_cmdline):
		for i, (pane_info, pane) in enumerate(zip(pane_infos, panes)):
			try:
				path = paths_on_cmdline[i]
			except IndexError:
				path = None
			yield pane, path, pane_info
	def _init_pane(self, pane, cmdline, pane_info):
		if cmdline:
			path = cmdline if '://' in cmdline else make_absolute(cmdline, getcwd())
		else:
			# Note that pane_info['location'] may be None if the pane hadn't
			# yet received a location the last time fman was closed. This
			# likely happens when an error occurs during startup.
			# To cope with this, we use the below instead of
			#     pane_info.get('location', expanduser('~')).
			path = pane_info.get('location')
			if not path or path == 'null://':
				path = expanduser('~')
		# Set before loading, so the location change lands on the restored tabs.
		pane._widget.set_tabs(PaneTabs.from_settings(
			pane_info.get(TABS_KEY), pane_info.get(ACTIVE_TAB_KEY),
			path if '://' in path else as_url(path),
			pane_info.get(TAB_NAMES_KEY)
		))
		miller_columns = pane_info.get('miller_columns')
		if miller_columns and cmdline:
			pane._widget.set_miller_columns_view(True)
		elif miller_columns:
			# 'location' is the active column's folder; the columns start at
			# the root, so open that and let the pane reopen the rest.
			pane._widget.restore_miller_columns(
				miller_columns, pane_info.get('miller_active_column') or 0
			)
			path = miller_columns[0]
		self.open_path_in_pane(pane, path, error_label=cmdline)
		pane._widget.set_compact_view(pane_info.get('compact_view') is True)
		pane._widget.set_thumbnail_view(
			pane_info.get('thumbnail_view') is True
		)
		col_widths = pane_info.get('col_widths')
		if col_widths:
			try:
				pane._widget.set_column_widths(col_widths)
			except ValueError:
				# This for instance happens when the old and new numbers of
				# columns don't match (eg. 2 columns before, 3 now).
				pass
	def open_path_in_pane(self, pane, path, error_label=None):
		# Resolve a filesystem path or URL into a pane location and load it.
		# If path points at a file, its parent dir is opened and the cursor is
		# placed on the file. Shared by startup and single-instance forwarding.
		url = path if '://' in path else as_url(path)
		callback = None
		home_dir = as_url(expanduser('~'))
		try:
			if self._exists_and_is_dir(url):
				location = url
			elif self._fs.exists(url):
				location = dirname(url)
				def callback(pane=pane, url=url):
					try:
						pane.place_cursor_at(url)
					except ValueError:
						pass
			else:
				location = get_existing_pardir(url, self._exists_and_is_dir) \
						   or home_dir
			pane.set_path(location, callback)
		except Exception:
			msg = 'Could not load folder %s.' % \
			      (error_label or as_human_readable(url))
			self._error_handler.report(msg, exc=False)
			try:
				pane.set_path(home_dir)
			except FileNotFoundError:
				# This can happen for two reasons:
				#  1) The file:// system isn't loaded.
				#  2) The home directory doesn't exist.
				# Some research showed that 1) is surprisingly common. But there
				# was no indication that it was caused by a bug in fman itself.
				# Maybe the users modified the source code of the Core plugin in
				# such a way that the file:// system failed to load.
				root = as_url(Path(sys.executable).anchor)
				try:
					pane.set_path(root)
				except Exception:
					_LOG.exception('Could not open %s.', root)
	def _exists_and_is_dir(self, url):
		try:
			return self._fs.is_dir(url)
		except FileNotFoundError:
			return False
	def on_close(self, main_window):
		self._settings['window_geometry'] = _encode(main_window.saveGeometry())
		self._settings['window_state'] = \
			_encode(main_window.saveState(self._MAIN_WINDOW_VERSION))
		pane_states = incognito.get_pane_states()
		if incognito.is_incognito() and pane_states:
			self._settings['panes'] = [
				self._read_pane_settings(pane, state.location, state.tabs)
				for pane, state in zip(main_window.get_panes(), pane_states)
			]
		elif not incognito.is_incognito():
			self._settings['panes'] = \
				list(map(self._read_pane_settings, main_window.get_panes()))
		# Incognito saves the pre-mode snapshot so private navigation isn't restored.
		self._settings['fman_version'] = self._fman_version
		try:
			self._settings.flush()
		except OSError:
			pass
	def _read_pane_settings(self, pane, location=None, tabs=None):
		miller = pane.get_miller_columns()
		if miller and location is not None:
			# Incognito: keep the view, not the private navigation inside it.
			miller = [location], 0
		if location is None:
			location = pane.get_location()
			tabs = tab_settings(pane.get_tabs(), location)
		elif tabs is None:
			# An incognito snapshot without tabs keeps one tab at its folder.
			tabs = tab_settings(PaneTabs(TabState(location)), location)
		return {
			**tabs,
			'location': location,
			'col_widths': pane.get_column_widths(),
			'hidden': pane.isHidden(),
			'compact_view': pane.is_compact_view(),
			'thumbnail_view': pane.is_thumbnail_view(),
			'miller_columns': list(miller[0]) if miller else None,
			'miller_active_column': miller[1] if miller else None
		}

def _apply_pane_visibility(panes, pane_infos, single_pane):
	hidden_flags = [bool(info.get('hidden')) for info in pane_infos]
	if single_pane and not any(hidden_flags):
		hidden_flags = [i > 0 for i in range(len(panes))]
	if not all(hidden_flags):
		for pane, is_hidden in zip(panes, hidden_flags):
			pane._widget.setVisible(not is_hidden)

def _encode(bytes_):
	return b64encode(bytes_).decode('ascii')

def _decode(str_b64):
	return b64decode(str_b64)
