import os
import tempfile
from core.commands.updates import CheckForUpdates
from core.updates import UpdateStatus
from fman import NO, YES, links
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError


class CheckForUpdatesTest(TestCase):
	def setUp(self):
		self.patches = {}
		for name in (
			'check_for_update', 'show_alert', 'load_json', 'save_json',
			'QDesktopServices', 'show_status_message', 'clear_status_message',
			'submit_task', 'Popen', 'sys', 'PLATFORM', 'net.download',
			'portable_app_dir', 'extract_update', 'start_swap',
			'auto_update.is_enabled', 'auto_update.is_supported',
			'auto_update.is_check_due', 'auto_update.installer_parameters',
			'auto_update.start_installer',
			'show_update_countdown',
		):
			p = patch('core.commands.updates.' + name, 'Linux') \
				if name == 'PLATFORM' else patch('core.commands.updates.' + name)
			self.patches[name] = p.start()
			self.addCleanup(p.stop)
		self.patches['load_json'].return_value = {}
		self.patches['portable_app_dir'].return_value = None
		self.patches['auto_update.is_enabled'].return_value = False
		self.patches['auto_update.is_supported'].return_value = True
		self.patches['auto_update.is_check_due'].return_value = True
		self.patches['auto_update.installer_parameters'].return_value = (
			'/S silent parameters'
		)
		self.patches['auto_update.start_installer'].return_value = True
		self.patches['check_for_update'].return_value = UpdateStatus(
			'1.7.13', '1.8.0'
		)

	def test_alias(self):
		self.assertEqual(('Check for updates',), CheckForUpdates.aliases)

	def test_manual_yes_on_linux_opens_release_page(self):
		self.patches['show_alert'].return_value = YES
		CheckForUpdates(None)()
		url = self.patches['QDesktopServices'].openUrl.call_args.args[0]
		self.assertEqual(links.RELEASES, url.toString())
		self.patches['clear_status_message'].assert_called_once()

	def test_manual_yes_on_windows_downloads_and_runs_installer(self):
		self._download_update('Windows', self._write_download)
		url = self.patches['net.download'].call_args.args[0]
		path = self.patches['net.download'].call_args.args[1]
		self.assertEqual(
			'https://github.com/%s/releases/download/1.8.0/fmanSetup.exe'
			% links.GITHUB_REPO,
			url
		)
		self.assertEqual('fmanSetup.exe', os.path.basename(path))
		self.patches['auto_update.start_installer'].assert_called_once_with(
			path, None
		)
		self.patches['Popen'].assert_not_called()
		self.patches['sys'].exit.assert_called_once_with(0)
		self.patches['extract_update'].assert_not_called()
		self.patches['start_swap'].assert_not_called()

	def test_manual_yes_on_portable_windows_downloads_and_starts_swap(self):
		app_dir = 'portable-app'
		self.patches['portable_app_dir'].return_value = app_dir
		self.patches['extract_update'].return_value = 'extracted/fman++'
		self._download_update('Windows', self._write_download)

		url = self.patches['net.download'].call_args.args[0]
		path = self.patches['net.download'].call_args.args[1]
		self.assertTrue(url.endswith('/fmanPortable.zip'))
		self.assertEqual('fmanPortable.zip', os.path.basename(path))
		self.assertIn(
			'replace this portable copy',
			self.patches['show_alert'].call_args.args[0]
		)
		self.patches['extract_update'].assert_called_once_with(
			path, os.path.join(os.path.dirname(path), 'fman-portable-update')
		)
		self.patches['start_swap'].assert_called_once_with(
			'extracted/fman++', app_dir
		)
		self.patches['Popen'].assert_not_called()
		self.patches['sys'].exit.assert_called_once_with(0)

	def test_manual_yes_with_automatic_updates_uses_silent_installer(self):
		self.patches['auto_update.is_enabled'].return_value = True
		self.patches['show_alert'].return_value = YES
		self.patches['submit_task'].side_effect = lambda task: task()
		self.patches['net.download'].side_effect = self._write_download
		with tempfile.TemporaryDirectory() as directory:
			with patch(
				'core.commands.updates.tempfile.gettempdir', return_value=directory
			):
				with patch('core.commands.updates.PLATFORM', 'Windows'):
					CheckForUpdates(None)()
		path = self.patches['net.download'].call_args.args[1]
		self.patches['auto_update.start_installer'].assert_called_once_with(
			path, '/S silent parameters'
		)
		self.patches['Popen'].assert_not_called()
		self.patches['sys'].exit.assert_called_once_with(0)

	def test_manual_yes_uses_wizard_when_automatic_install_is_unsupported(self):
		self.patches['auto_update.is_enabled'].return_value = True
		self.patches['auto_update.is_supported'].return_value = False
		self._download_update('Windows', self._write_download)
		path = self.patches['net.download'].call_args.args[1]
		self.patches['auto_update.start_installer'].assert_called_once_with(
			path, None
		)
		self.patches['Popen'].assert_not_called()

	def test_silent_automatic_check_returns_when_not_due(self):
		self.patches['auto_update.is_enabled'].return_value = True
		self.patches['auto_update.is_check_due'].return_value = False
		CheckForUpdates(None)(silent=True)
		self.patches['auto_update.is_check_due'].assert_called_once_with()
		self.patches['check_for_update'].assert_not_called()
		self.patches['show_alert'].assert_not_called()

	def test_silent_fallback_check_returns_when_not_due(self):
		self.patches['auto_update.is_enabled'].return_value = False
		self.patches['auto_update.is_check_due'].return_value = False
		CheckForUpdates(None)(silent=True)
		self.patches['auto_update.is_check_due'].assert_called_once_with()
		self.patches['check_for_update'].assert_not_called()
		self.patches['show_alert'].assert_not_called()

	def test_silent_automatic_check_counts_down_then_runs_silent_installer(self):
		self.patches['auto_update.is_enabled'].return_value = True
		self.patches['show_update_countdown'].return_value = True
		self.patches['submit_task'].side_effect = lambda task: task()
		self.patches['net.download'].side_effect = self._write_download
		with tempfile.TemporaryDirectory() as directory:
			with patch(
				'core.commands.updates.tempfile.gettempdir', return_value=directory
			):
				with patch('core.commands.updates.PLATFORM', 'Windows'):
					CheckForUpdates(None)(silent=True)
		self.patches['show_update_countdown'].assert_called_once_with(
			'fman++ 1.8.0 is available (installed: 1.7.13). Updating in %d s.',
			30
		)
		self.patches['show_alert'].assert_not_called()
		path = self.patches['net.download'].call_args.args[1]
		self.patches['auto_update.start_installer'].assert_called_once_with(
			path, '/S silent parameters'
		)
		self.patches['Popen'].assert_not_called()
		self.patches['sys'].exit.assert_called_once_with(0)

	def test_cancelled_automatic_countdown_repeats_on_next_due_check(self):
		self.patches['auto_update.is_enabled'].return_value = True
		self.patches['show_update_countdown'].return_value = False
		CheckForUpdates(None)(silent=True)
		CheckForUpdates(None)(silent=True)
		self.assertEqual(2, self.patches['show_update_countdown'].call_count)
		self.patches['show_alert'].assert_not_called()
		self.patches['net.download'].assert_not_called()
		self.patches['Popen'].assert_not_called()
		self.patches['sys'].exit.assert_not_called()

	def test_automatic_updates_do_not_change_portable_manual_update(self):
		self.patches['auto_update.is_enabled'].return_value = True
		self.patches['auto_update.is_supported'].return_value = False
		self.patches['portable_app_dir'].return_value = 'portable-app'
		self.patches['extract_update'].return_value = 'extracted/fman++'
		self._download_update('Windows', self._write_download)
		path = self.patches['net.download'].call_args.args[1]
		self.assertEqual('fmanPortable.zip', os.path.basename(path))
		self.patches['extract_update'].assert_called_once()
		self.patches['auto_update.start_installer'].assert_not_called()
		self.patches['show_update_countdown'].assert_not_called()

	def test_invalid_portable_archive_reports_error_and_opens_releases(self):
		self.patches['portable_app_dir'].return_value = 'portable-app'
		self.patches['extract_update'].side_effect = ValueError('invalid archive')
		self._download_update('Windows', self._write_download)

		self.assertTrue(any(
			'Could not download the update' in call.args[0]
			for call in self.patches['show_alert'].call_args_list[1:]
		))
		url = self.patches['QDesktopServices'].openUrl.call_args.args[0]
		self.assertEqual(links.RELEASES, url.toString())
		self.patches['start_swap'].assert_not_called()
		self.patches['sys'].exit.assert_not_called()

	def test_manual_yes_on_mac_opens_downloaded_dmg(self):
		with patch('core.commands.updates.mac_architecture', return_value='arm64'):
			self._download_update('Mac', self._write_download)
		url = self.patches['net.download'].call_args.args[0]
		path = self.patches['net.download'].call_args.args[1]
		self.assertEqual(
			'https://github.com/%s/releases/download/1.8.0/fman-arm64.dmg'
			% links.GITHUB_REPO,
			url
		)
		self.assertEqual('fman-arm64.dmg', os.path.basename(path))
		self.patches['Popen'].assert_called_once_with(['open', path])
		self.patches['sys'].exit.assert_not_called()

	def test_intel_mac_downloads_the_intel_disk_image(self):
		with patch('core.commands.updates.mac_architecture', return_value='x86_64'):
			self._download_update('Mac', self._write_download)
		path = self.patches['net.download'].call_args.args[1]
		self.assertEqual('fman-x86_64.dmg', os.path.basename(path))

	def test_apple_silicon_falls_back_to_intel_image_when_arm64_is_missing(self):
		with patch('core.commands.updates.mac_architecture', return_value='arm64'):
			self._download_update('Mac', self._missing_arm64_download)
		urls = [call.args[0] for call in self.patches['net.download'].call_args_list]
		self.assertEqual(['fman-arm64.dmg', 'fman-x86_64.dmg'], [
			url.rsplit('/', 1)[1] for url in urls
		])
		path = self.patches['Popen'].call_args.args[0][1]
		self.assertEqual('fman-x86_64.dmg', os.path.basename(path))
		self.assertEqual(1, self.patches['show_alert'].call_count)

	def test_apple_silicon_offline_does_not_try_intel_image(self):
		with patch('core.commands.updates.mac_architecture', return_value='arm64'):
			self._download_update('Mac', self._fail_download)
		self.assertEqual(1, self.patches['net.download'].call_count)
		self.assertIn(
			'Could not download the update',
			self.patches['show_alert'].call_args.args[0]
		)
		self.patches['Popen'].assert_not_called()

	def test_intel_mac_missing_image_reports_error(self):
		with patch('core.commands.updates.mac_architecture', return_value='x86_64'):
			self._download_update('Mac', self._not_found_download)
		self.assertEqual(1, self.patches['net.download'].call_count)
		self.assertIn(
			'Could not download the update',
			self.patches['show_alert'].call_args.args[0]
		)
		self.patches['Popen'].assert_not_called()

	def test_installer_not_started_keeps_fman_running(self):
		self.patches['auto_update.start_installer'].return_value = False
		self._download_update('Windows', self._write_download)
		self.patches['auto_update.start_installer'].assert_called_once()
		self.patches['sys'].exit.assert_not_called()

	def test_download_error_reports_and_opens_release_page(self):
		self._download_update('Windows', self._fail_download)
		self.assertTrue(any(
			'Could not download the update' in call.args[0]
			for call in self.patches['show_alert'].call_args_list[1:]
		))
		url = self.patches['QDesktopServices'].openUrl.call_args.args[0]
		self.assertEqual(links.RELEASES, url.toString())
		self.patches['Popen'].assert_not_called()

	def test_canceled_download_has_no_follow_up(self):
		self._download_update('Windows', lambda _url, _path, _task: None)
		self.patches['Popen'].assert_not_called()
		self.patches['sys'].exit.assert_not_called()
		self.assertEqual(1, self.patches['show_alert'].call_count)

	def _download_update(self, platform, download):
		self.patches['show_alert'].return_value = YES
		self.patches['submit_task'].side_effect = lambda task: task()
		self.patches['net.download'].side_effect = download
		with tempfile.TemporaryDirectory() as directory:
			with patch(
				'core.commands.updates.tempfile.gettempdir', return_value=directory
			):
				with patch('core.commands.updates.PLATFORM', platform):
					CheckForUpdates(None)()

	@staticmethod
	def _write_download(_url, path, _task):
		with open(path, 'wb') as downloaded:
			downloaded.write(b'installer')

	@staticmethod
	def _fail_download(*_args):
		raise URLError('offline')

	@staticmethod
	def _not_found_download(url, _path, _task):
		raise HTTPError(url, 404, 'Not Found', {}, None)

	@classmethod
	def _missing_arm64_download(cls, url, path, task):
		if url.endswith('fman-arm64.dmg'):
			cls._not_found_download(url, path, task)
		cls._write_download(url, path, task)

	def test_manual_no_does_not_open_page(self):
		self.patches['show_alert'].return_value = NO
		CheckForUpdates(None)()
		self.patches['QDesktopServices'].openUrl.assert_not_called()

	def test_manual_up_to_date_reports_result(self):
		self.patches['check_for_update'].return_value = UpdateStatus(
			'1.8.0', '1.8.0'
		)
		CheckForUpdates(None)()
		self.patches['show_alert'].assert_called_once_with(
			'fman++ 1.8.0 is up to date.'
		)

	def test_manual_failures_report_error(self):
		for error in (URLError('offline'), ValueError('bad tag'), KeyError('tag')):
			with self.subTest(error=error):
				self.patches['show_alert'].reset_mock()
				self.patches['check_for_update'].side_effect = error
				CheckForUpdates(None)()
				self.assertIn(
					'Could not check for updates',
					self.patches['show_alert'].call_args.args[0]
				)

	def test_silent_no_update_or_error_is_quiet(self):
		self.patches['check_for_update'].return_value = UpdateStatus(
			'1.8.0', '1.8.0'
		)
		CheckForUpdates(None)(silent=True)
		self.patches['check_for_update'].side_effect = URLError('offline')
		CheckForUpdates(None)(silent=True)
		self.patches['show_alert'].assert_not_called()

	def test_silent_new_update_announces_once(self):
		CheckForUpdates(None)(silent=True)
		self.patches['show_alert'].assert_called_once()
		self.patches['save_json'].assert_called_once_with('Update Check.json')
		self.assertEqual(
			'1.8.0', self.patches['load_json'].return_value['announced']
		)
		self.patches['show_alert'].reset_mock()
		CheckForUpdates(None)(silent=True)
		self.patches['show_alert'].assert_not_called()

	def test_manual_ignores_prior_announcement(self):
		self.patches['load_json'].return_value = {'announced': '1.8.0'}
		CheckForUpdates(None)()
		self.patches['show_alert'].assert_called_once()
