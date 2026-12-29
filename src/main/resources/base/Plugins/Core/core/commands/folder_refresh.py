"""Refresh folders by polling.

Filesystem watchers lock Windows drives. So local folders there are checked for
new, removed and renamed files instead, which costs one stat() however large the
folder is. The full refresh is opt-in: it re-reads the folder every time.
"""
from collections import namedtuple
from core.commands.util import WindowsOnly
from core.settings import get_setting, save_setting, SETTINGS_FILE
from fman import (
	ApplicationCommand, DirectoryPaneListener, PLATFORM, show_status_message
)
from fman.impl.util.qt.thread import run_in_main_thread
from PyQt5.QtCore import QStorageInfo, Qt, QTimer
from PyQt5.QtWidgets import QApplication
from weakref import WeakSet


__all__ = [
	'RefreshFolders', 'ToggleLocalFolderRefresh', 'ToggleNetworkFolderRefresh',
	'ToggleFtpFolderRefresh', 'ToggleLocalFolderChangeDetection'
]

_Category = namedtuple(
	'_Category', ('name', 'enabled_key', 'seconds_key', 'label')
)
LOCAL = _Category(
	'local', 'refresh_local_folders', 'local_folder_refresh_seconds', 'Local'
)
NETWORK = _Category(
	'network', 'refresh_network_folders', 'network_folder_refresh_seconds', 'Network'
)
FTP = _Category(
	'ftp', 'refresh_ftp_folders', 'ftp_folder_refresh_seconds', 'FTP'
)
_DEFAULT_SECONDS = 5
_DETECT_CHANGES_KEY = 'detect_local_folder_changes'
_CHANGE_CHECK_SECONDS = 2
_FTP_SCHEMES = ('ftp://', 'ftps://', 'sftp://')
# The file system types macOS mounts shares with (`mount` lists them).
_MAC_NETWORK_FILE_SYSTEMS = frozenset({'smbfs', 'afpfs', 'nfs', 'webdav'})
_listeners = WeakSet()


def _category_of(url):
	if url.startswith(_FTP_SCHEMES):
		return FTP
	if url.startswith('network://'):
		return NETWORK
	if not url.startswith('file://'):
		return None
	path = url[len('file://'):]
	if PLATFORM == 'Windows':
		if path.startswith('//'):
			return NETWORK
		if len(path) >= 4 and path[0] == '/' and path[2] == ':':
			drive = path[1:3]
		elif len(path) >= 3 and path[1] == ':':
			drive = path[:2]
		else:
			drive = None
		if drive is not None and _is_remote(drive + '\\'):
			return NETWORK
	elif PLATFORM == 'Mac' and _is_mac_network_mount(path):
		return NETWORK
	return LOCAL


def _is_mac_network_mount(path):
	# Shares appear as ordinary folders under /Volumes, and FSEvents misses
	# changes other computers make there; only the mount's type tells.
	fs_type = bytes(QStorageInfo(path).fileSystemType()).decode('ascii', 'replace')
	return fs_type in _MAC_NETWORK_FILE_SYSTEMS


def _is_remote(path):
	from core.fs.local.windows.drives import _is_remote as is_remote
	return is_remote(path)


def _is_enabled(category):
	return get_setting(SETTINGS_FILE, category.enabled_key, False) is True


def _change_detection_is_enabled():
	return get_setting(SETTINGS_FILE, _DETECT_CHANGES_KEY, True) is True


def _get_refresh_seconds(category):
	seconds = get_setting(SETTINGS_FILE, category.seconds_key, _DEFAULT_SECONDS)
	if type(seconds) is not int or seconds < 1:
		return _DEFAULT_SECONDS
	return seconds


class RefreshFolders(DirectoryPaneListener):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._timer = None
		self._category = None
		self._full_refresh = False
		_listeners.add(self)

	def on_path_changed(self):
		self._category = _category_of(self.pane.get_path())
		_update_refresh_timer(self)

	def _on_tick(self):
		if self._full_refresh:
			app = QApplication.instance()
			if app is not None \
					and app.applicationState() == Qt.ApplicationActive:
				self.pane._widget.reload_unless_pending()
			return
		# Also in the background: during a download, the browser is in front.
		window = self.pane._widget.window
		if window.isVisible() and not window.isMinimized():
			self.pane._widget.reload_unless_pending(only_if_changed=True)


@run_in_main_thread
def _update_refresh_timer(listener):
	if listener._timer is None:
		listener._timer = QTimer(listener.pane._widget)
		listener._timer.timeout.connect(listener._on_tick)
	category = listener._category
	listener._full_refresh = category is not None and _is_enabled(category)
	if listener._full_refresh:
		listener._timer.start(_get_refresh_seconds(category) * 1000)
	elif category is LOCAL and PLATFORM == 'Windows' \
			and _change_detection_is_enabled():
		listener._timer.start(_CHANGE_CHECK_SECONDS * 1000)
	else:
		listener._timer.stop()


def _update_all_timers():
	for listener in list(_listeners):
		_update_refresh_timer(listener)


def _toggle(category):
	_save_switch(
		category.enabled_key, not _is_enabled(category),
		category.label + ' folder refresh', _get_refresh_seconds(category)
	)


def _save_switch(key, enabled, label, seconds):
	save_setting(SETTINGS_FILE, key, enabled)
	_update_all_timers()
	message = '%s: %s' % (label, 'on' if enabled else 'off')
	if enabled:
		message += ' (every %d s)' % seconds
	show_status_message(message, timeout_secs=3)


class ToggleLocalFolderRefresh(ApplicationCommand):
	aliases = ('Toggle local folder refresh',)

	def __call__(self):
		_toggle(LOCAL)


class ToggleNetworkFolderRefresh(ApplicationCommand):
	aliases = ('Toggle network folder refresh',)

	def __call__(self):
		_toggle(NETWORK)


class ToggleFtpFolderRefresh(ApplicationCommand):
	aliases = ('Toggle FTP folder refresh',)

	def __call__(self):
		_toggle(FTP)


class ToggleLocalFolderChangeDetection(WindowsOnly, ApplicationCommand):
	aliases = ('Toggle local folder change detection',)

	def __call__(self):
		_save_switch(
			_DETECT_CHANGES_KEY, not _change_detection_is_enabled(),
			'Local folder change detection', _CHANGE_CHECK_SECONDS
		)
