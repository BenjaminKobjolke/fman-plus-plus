from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

from fman import PLATFORM
from PyQt5.QtCore import QByteArray, Qt, QTimer
from PyQt5.QtWidgets import QWidget

from core.commands.folder_refresh import (
	FTP, LOCAL, NETWORK, RefreshFolders, ToggleLocalFolderChangeDetection,
	_category_of, _get_refresh_seconds, _is_enabled, _toggle, _update_refresh_timer
)


class CategoryOfTest(TestCase):
	def test_classifies_local_network_and_ftp_locations(self):
		self.assertIs(LOCAL, _category_of('file://C:/x'))
		if PLATFORM == 'Windows':
			# Only Windows has UNC paths; elsewhere //server is a local folder.
			self.assertIs(NETWORK, _category_of('file:////server/share'))
		self.assertIs(NETWORK, _category_of('network://'))
		for url in (
			'ftp://host/path', 'ftps://host/path', 'sftp://host/path'
		):
			with self.subTest(url=url):
				self.assertIs(FTP, _category_of(url))

	def test_classifies_mac_network_mounts_by_file_system_type(self):
		# FSEvents misses changes other computers make on a mounted share.
		for fs_type, category in (
			(b'smbfs', NETWORK), (b'afpfs', NETWORK), (b'nfs', NETWORK),
			(b'webdav', NETWORK), (b'apfs', LOCAL), (b'', LOCAL),
		):
			with self.subTest(fs_type=fs_type), \
					patch('core.commands.folder_refresh.PLATFORM', 'Mac'), \
					patch(
						'core.commands.folder_refresh.QStorageInfo'
					) as storage:
				storage.return_value.fileSystemType.return_value = \
					QByteArray(fs_type)
				self.assertIs(category, _category_of('file:///Volumes/share/x'))
				storage.assert_called_once_with('/Volumes/share/x')

	@skipUnless(PLATFORM == 'Mac', 'Reads the real root volume')
	def test_mac_root_volume_is_local(self):
		self.assertIs(LOCAL, _category_of('file:///'))

	def test_classifies_mapped_drives_as_network_only_on_windows(self):
		with (
			patch('core.commands.folder_refresh.PLATFORM', 'Windows'),
			patch('core.commands.folder_refresh._is_remote', return_value=True)
		):
			self.assertIs(NETWORK, _category_of('file://Z:/x'))
		with (
			patch('core.commands.folder_refresh.PLATFORM', 'Linux'),
			patch(
				'core.commands.folder_refresh._is_remote', return_value=True
			) as is_remote
		):
			self.assertIs(LOCAL, _category_of('file://Z:/x'))
			is_remote.assert_not_called()

	def test_ignores_non_refreshable_schemes(self):
		self.assertIsNone(_category_of('drives://'))
		self.assertIsNone(_category_of('zip://archive.zip'))


class RefreshSettingsTest(TestCase):
	def test_absent_interval_uses_five_seconds(self):
		with patch('core.commands.folder_refresh.get_setting', return_value=5):
			self.assertEqual(5, _get_refresh_seconds(LOCAL))

	def test_valid_interval_is_used(self):
		with patch('core.commands.folder_refresh.get_setting', return_value=30):
			self.assertEqual(30, _get_refresh_seconds(NETWORK))

	def test_invalid_intervals_use_five_seconds(self):
		for value in (0, -1, '5', True, None):
			with (
				self.subTest(value=value),
				patch(
					'core.commands.folder_refresh.get_setting', return_value=value
				)
			):
				self.assertEqual(5, _get_refresh_seconds(FTP))

	def test_only_true_enables_refresh(self):
		for value, expected in (
			(None, False), (False, False), (1, False), (True, True)
		):
			with (
				self.subTest(value=value),
				patch(
					'core.commands.folder_refresh.get_setting', return_value=value
				)
			):
				self.assertEqual(expected, _is_enabled(LOCAL))


class RefreshModeTest(TestCase):
	def test_local_folders_are_checked_for_changes_by_default(self):
		self._update(LOCAL)
		self._listener._timer.start.assert_called_once_with(2000)

	def test_other_folders_are_not_checked_by_default(self):
		for category in (NETWORK, FTP, None):
			with self.subTest(category=category):
				self._listener._timer.reset_mock()
				self._update(category)
				self._listener._timer.start.assert_not_called()
				self._listener._timer.stop.assert_called_once_with()

	def test_mac_and_linux_rely_on_their_watcher(self):
		for platform in ('Mac', 'Linux'):
			with self.subTest(platform=platform):
				self._listener._timer.reset_mock()
				self._update(LOCAL, platform)
				self._listener._timer.start.assert_not_called()

	def test_setting_turns_the_check_off(self):
		self._settings['detect_local_folder_changes'] = False
		self._update(LOCAL)
		self._listener._timer.start.assert_not_called()

	def test_full_refresh_takes_precedence(self):
		self._settings[LOCAL.enabled_key] = True
		self._update(LOCAL)
		self._listener._timer.start.assert_called_once_with(5000)
		self._tick(Qt.ApplicationActive)
		self._reload.assert_called_once_with()

	def test_full_refresh_needs_the_active_window(self):
		self._settings[LOCAL.enabled_key] = True
		self._update(LOCAL)
		self._tick(Qt.ApplicationInactive)
		self._reload.assert_not_called()

	def test_check_also_runs_in_the_background(self):
		self._tick(Qt.ApplicationInactive)
		self._reload.assert_called_once_with(only_if_changed=True)

	def test_check_skips_minimized_and_hidden_windows(self):
		for visible, minimized in ((True, True), (False, False)):
			with self.subTest(visible=visible, minimized=minimized):
				self._window.isVisible.return_value = visible
				self._window.isMinimized.return_value = minimized
				self._tick(Qt.ApplicationInactive)
				self._reload.assert_not_called()

	def _update(self, category, platform='Windows'):
		self._listener._category = category
		with patch('core.commands.folder_refresh.PLATFORM', platform):
			_update_refresh_timer.__wrapped__(self._listener)

	def _tick(self, state):
		with patch('core.commands.folder_refresh.QApplication') as app:
			app.instance.return_value.applicationState.return_value = state
			self._listener._on_tick()

	def setUp(self):
		self._settings = {}
		patcher = patch(
			'core.commands.folder_refresh.get_setting',
			side_effect=lambda _, key, default: self._settings.get(key, default)
		)
		patcher.start()
		self.addCleanup(patcher.stop)
		pane = MagicMock()
		self._reload = pane._widget.reload_unless_pending
		self._window = pane._widget.window = MagicMock(spec=QWidget)
		self._window.isVisible.return_value = True
		self._window.isMinimized.return_value = False
		self._listener = RefreshFolders(pane)
		self._listener._timer = MagicMock(spec=QTimer)
		self._listener._category = LOCAL


class ToggleFolderRefreshTest(TestCase):
	def test_toggles_change_detection_off(self):
		with (
			patch('core.commands.folder_refresh.get_setting', return_value=True),
			patch('core.commands.folder_refresh.save_setting') as save_setting,
			patch(
				'core.commands.folder_refresh._update_all_timers'
			) as update_all_timers,
			patch(
				'core.commands.folder_refresh.show_status_message'
			) as show_status_message
		):
			command = ToggleLocalFolderChangeDetection
			command.__new__(command)()

		save_setting.assert_called_once_with(
			'Core Settings.json', 'detect_local_folder_changes', False
		)
		update_all_timers.assert_called_once_with()
		show_status_message.assert_called_once_with(
			'Local folder change detection: off', timeout_secs=3
		)

	def test_toggle_saves_value_and_updates_all_timers(self):
		with (
			patch('core.commands.folder_refresh.get_setting', return_value=False),
			patch('core.commands.folder_refresh.save_setting') as save_setting,
			patch(
				'core.commands.folder_refresh._update_all_timers'
			) as update_all_timers,
			patch(
				'core.commands.folder_refresh.show_status_message'
			) as show_status_message
		):
			_toggle(NETWORK)

		save_setting.assert_called_once_with(
			'Core Settings.json', NETWORK.enabled_key, True
		)
		update_all_timers.assert_called_once_with()
		show_status_message.assert_called_once_with(
			'Network folder refresh: on (every 5 s)', timeout_secs=3
		)

	def test_toggle_off_preserves_the_saved_interval(self):
		with (
			patch('core.commands.folder_refresh.get_setting', return_value=True),
			patch('core.commands.folder_refresh.save_setting') as save_setting,
			patch('core.commands.folder_refresh._update_all_timers'),
			patch(
				'core.commands.folder_refresh.show_status_message'
			) as show_status_message
		):
			_toggle(FTP)

		save_setting.assert_called_once_with(
			'Core Settings.json', FTP.enabled_key, False
		)
		show_status_message.assert_called_once_with(
			'FTP folder refresh: off', timeout_secs=3
		)
