from core.commands.opening import (
	OpenDirectory, OpenOrView, ViewFile, ViewFileInOtherPane, _open_files,
	_local_copy, _open_local_files_win,
)
from core.tests.commands import FakePane, FakeWindow
from fman import NO, PLATFORM, YES
from fman.url import as_url
from io import UnsupportedOperation
from tempfile import NamedTemporaryFile, mkdtemp
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

import os
import shutil

def _write_temp_file(test_case, data):
	f = NamedTemporaryFile(delete=False)
	try:
		f.write(data)
	finally:
		f.close()
	test_case.addCleanup(os.remove, f.name)
	return f.name


@skipUnless(PLATFORM == 'Windows', 'SMB login is a Windows feature')
class OpenDirectoryShareTest(TestCase):
	def test_permission_error_connects_and_retries_once(self):
		from core.commands.network_shares import ShareLogin

		pane = MagicMock()
		pane.set_path.side_effect = [PermissionError(), None]
		with patch('core.commands.opening.is_dir', return_value=True), \
				patch(
					'core.commands.network_shares.log_in_to_share',
					return_value=ShareLogin.CONNECTED
				), \
				patch('core.commands.opening.show_alert') as alert:
			OpenDirectory(pane)('file:////server/share')
		self.assertEqual(2, pane.set_path.call_count)
		alert.assert_not_called()

	def test_permission_error_while_checking_share_offers_login(self):
		from core.commands.network_shares import ShareLogin
		pane = MagicMock()
		with patch(
				'core.commands.opening.is_dir',
				side_effect=[PermissionError(), True]
		), patch(
				'core.commands.network_shares.log_in_to_share',
				return_value=ShareLogin.CONNECTED
		) as login:
			OpenDirectory(pane)('file:////server/share')
		login.assert_called_once_with('file:////server/share')
		pane.set_path.assert_called_once_with('file:////server/share', onerror=None)

	def test_local_permission_error_keeps_access_denied_alert(self):
		from core.commands.network_shares import ShareLogin
		pane = MagicMock()
		with patch('core.commands.opening.is_dir', side_effect=PermissionError()), \
				patch(
					'core.commands.network_shares.log_in_to_share',
					return_value=ShareLogin.NOT_A_SHARE
				), \
				patch('core.commands.opening.show_alert') as alert:
			OpenDirectory(pane)('file:///C:/private')
		alert.assert_called_once()

class OpenOrViewTest(TestCase):
	def test_dispatches_by_cursor_target(self):
		cases = (
			# label, is_dir, is_viewable, expected command
			('directory', True, True, 'open'),
			('file', False, True, 'view_file'),
			('binary', False, False, 'open'),
			(None, False, True, 'open'),
		)
		for label, cursor_is_dir, viewable, expected_command in cases:
			with self.subTest(label=label, viewable=viewable):
				url = 'file://' + label if label else None
				pane = FakePane(url=url)
				with patch(
						'core.commands.opening.is_dir_checked',
						return_value=cursor_is_dir
				), patch(
						'core.commands.opening._is_viewable',
						return_value=viewable
				):
					OpenOrView(pane)()
				self.assertEqual([expected_command], pane.commands_run)

	def test_archive_entry_is_extracted_once_then_viewed_or_opened(self):
		# The viewers only read local files, so an archive entry is copied out
		# first and the viewer is chosen on that copy.
		local = 'file:///tmp/fman-open-x/README.txt'
		for viewer, expected_command in ((MagicMock(), []), (None, ['open'])):
			with self.subTest(viewable=viewer is not None):
				pane = FakePane(url='zip:///a.zip/README.txt')
				with patch(
						'core.commands.opening.is_dir_checked', return_value=False
				), patch(
						'core.commands.opening._local_copy', return_value=local
				) as local_copy, patch(
						'core.commands.opening.viewer_for', return_value=viewer
				):
					OpenOrView(pane)()
				local_copy.assert_called_once_with('zip:///a.zip/README.txt')
				self.assertEqual(expected_command, pane.commands_run)
				if viewer:
					viewer.show.assert_called_once_with(pane, local)

	def test_archive_entry_that_cannot_be_copied_runs_nothing(self):
		pane = FakePane(url='zip:///a.zip/README.txt')
		with patch(
				'core.commands.opening.is_dir_checked', return_value=False
		), patch('core.commands.opening._local_copy', return_value=None):
			OpenOrView(pane)()
		self.assertEqual([], pane.commands_run)

	def test_unreadable_file_system_alerts_and_runs_nothing(self):
		# A share that went away: is_dir_checked(...) has alerted and answers
		# None. Stop there - delegating to `open` would only alert again.
		pane = FakePane(url='file://gone')
		with patch(
				'core.commands.opening.is_dir_checked', return_value=None
		), patch('core.commands.opening._is_viewable', return_value=True):
			OpenOrView(pane)()
		self.assertEqual([], pane.commands_run)

class OpenFileTypeActionsTest(TestCase):
	def test_only_fallback_paths_are_opened_by_the_os(self):
		with patch('core.commands.opening.is_file_url', return_value=True), \
				patch(
					'core.commands.opening.as_human_readable',
					side_effect=lambda url: url
				), \
				patch('core.commands.opening.run_file_type_actions',
					  return_value=['ordinary.txt']) as runner, \
				patch('core.commands.opening._open_local_files') as opener:
			_open_files(['file:///a.md', 'file:///b.txt'], MagicMock())
		self.assertEqual(['file:///a.md', 'file:///b.txt'], runner.call_args.args[0])
		opener.assert_called_once_with(['ordinary.txt'], runner.call_args.args[1])

	def test_does_not_call_os_opener_when_every_path_was_handled(self):
		with patch('core.commands.opening.is_file_url', return_value=True), \
				patch(
					'core.commands.opening.as_human_readable', return_value='file.md'
				), \
				patch('core.commands.opening.run_file_type_actions', return_value=[]), \
				patch('core.commands.opening._open_local_files') as opener:
			_open_files(['file:///a.md'], MagicMock())
		opener.assert_not_called()

	def test_can_bypass_file_type_actions(self):
		with patch('core.commands.opening.is_file_url', return_value=True), \
				patch(
					'core.commands.opening.as_human_readable', return_value='file.md'
				), \
				patch('core.commands.opening.run_file_type_actions') as runner, \
				patch('core.commands.opening._open_local_files') as opener:
			_open_files(['file:///a.md'], MagicMock(), use_file_type_actions=False)
		runner.assert_not_called()
		opener.assert_called_once_with(['file.md'], opener.call_args.args[1])

class LocalCopyTest(TestCase):
	def test_local_file_is_returned_unchanged(self):
		with patch('core.commands.opening.copy') as copy:
			self.assertEqual('file:///C:/a.txt', _local_copy('file:///C:/a.txt'))
		copy.assert_not_called()

	def test_archive_entry_is_copied_into_a_temp_dir(self):
		tmp = mkdtemp()
		self.addCleanup(shutil.rmtree, tmp)
		with patch('core.commands.opening.mkdtemp', return_value=tmp), \
				patch('core.commands.opening.copy') as copy:
			local = _local_copy('zip:///C:/a.zip/dir/README.txt')
		self.assertEqual(as_url(os.path.join(tmp, 'README.txt')), local)
		copy.assert_called_once_with('zip:///C:/a.zip/dir/README.txt', local)

	def test_file_system_without_copy_keeps_the_not_supported_alert(self):
		for error in (UnsupportedOperation(), NotImplementedError()):
			with self.subTest(error=type(error).__name__), \
					patch('core.commands.opening.copy', side_effect=error), \
					patch('core.commands.opening.mkdtemp', return_value='C:/t'), \
					patch('core.commands.util.show_alert') as alert:
				self.assertIsNone(_local_copy('ftp://host/a.txt', 'Viewing'))
			self.assertIn('Viewing files from ftp://', alert.call_args.args[0])

	def test_read_error_alerts(self):
		with patch('core.commands.opening.copy', side_effect=OSError('boom')), \
				patch('core.commands.opening.mkdtemp', return_value='C:/t'), \
				patch('core.commands.opening.show_alert') as alert:
			self.assertIsNone(_local_copy('zip:///C:/a.zip/a.txt'))
		self.assertIn('boom', alert.call_args.args[0])

	def test_open_files_hands_the_copy_to_the_os(self):
		with patch('core.commands.opening.resolve', side_effect=lambda u: u), \
				patch(
					'core.commands.opening._local_copy',
					return_value=as_url('C:\\t\\a.pdf')
				), \
				patch('core.commands.opening.run_file_type_actions',
					  side_effect=lambda paths, pane: paths), \
				patch('core.commands.opening._open_local_files') as opener:
			_open_files(['zip:///C:/a.zip/a.pdf'], MagicMock())
		self.assertEqual(
			[os.path.normpath('C:/t/a.pdf')],
			[os.path.normpath(p) for p in opener.call_args.args[0]]
		)

class OpenDisguisedProgramTest(TestCase):
	def _open(self, answer):
		with patch('core.commands.opening.is_file_url', return_value=True), \
				patch(
					'core.commands.opening.as_human_readable',
					side_effect=lambda url: url
				), \
				patch(
					'core.commands.opening.run_file_type_actions',
					side_effect=lambda paths, pane: paths
				), \
				patch('core.disguised_programs.get_setting', return_value=True), \
				patch('core.disguised_programs.show_alert', return_value=answer), \
				patch('core.commands.opening._open_local_files') as opener:
			_open_files(['file:///C:/x/invoice.pdf.exe'], MagicMock())
		return opener

	def test_no_keeps_the_disguised_program_closed(self):
		self._open(NO).assert_not_called()

	def test_yes_opens_the_disguised_program(self):
		opener = self._open(YES)
		self.assertEqual(
			['file:///C:/x/invoice.pdf.exe'], opener.call_args.args[0]
		)

@skipUnless(PLATFORM == 'Windows', '.lnk shortcuts are a Windows concept')
class OpenShortcutTest(TestCase):
	def test_shortcut_to_directory_navigates_instead_of_launching(self):
		# Upper case on purpose: Windows file names are case-insensitive.
		pane, shell_execute = self._open(r'C:\a\x.LNK', target='C:\\dir')
		pane.set_path.assert_called_once_with(as_url('C:\\dir'))
		shell_execute.assert_not_called()
	def test_shortcut_without_target_is_launched(self):
		pane, shell_execute = self._open(r'C:\a\x.lnk', target='')
		pane.set_path.assert_not_called()
		shell_execute.assert_called_once()
	def _open(self, path, target):
		pane = MagicMock()
		with patch(
				'core.commands.opening.shortcut_target', return_value=target
		), patch('core.commands.opening.is_dir', return_value=True), \
				patch('win32api.ShellExecute') as shell_execute:
			_open_local_files_win([path], pane)
		return pane, shell_execute

@skipUnless(PLATFORM == 'Windows', 'ShellExecute is a Windows API')
class OpenFailureTest(TestCase):
	path = r'C:\a\x.json'

	def test_yes_opens_the_windows_open_with_dialog(self):
		import pywintypes
		error = pywintypes.error(
			31, 'ShellExecute',
			'A device attached to the system is not functioning.'
		)
		pane, shell_execute, show_alert = self._open(
			[error, None], return_value=self._yes()
		)
		self.assertIn(self.path, show_alert.call_args[0][0])
		self.assertEqual(2, shell_execute.call_count)
		self.assertEqual('openas', shell_execute.call_args.args[1])
		self.assertEqual(self.path, shell_execute.call_args.args[2])

	def test_no_does_not_open_the_windows_dialog(self):
		import pywintypes
		error = pywintypes.error(
			31, 'ShellExecute',
			'A device attached to the system is not functioning.'
		)
		_, shell_execute, show_alert = self._open([error], return_value=self._no())
		show_alert.assert_called_once()
		shell_execute.assert_called_once()

	def test_cancelled_uac_prompt_stays_silent(self):
		import pywintypes
		from winerror import ERROR_CANCELLED
		error = pywintypes.error(
			ERROR_CANCELLED, 'ShellExecute',
			'The operation was canceled by the user.'
		)
		_, shell_execute, show_alert = self._open([error])
		show_alert.assert_not_called()
		shell_execute.assert_called_once()

	def test_open_with_failure_shows_a_fallback_alert(self):
		import pywintypes
		error = pywintypes.error(
			31, 'ShellExecute',
			'A device attached to the system is not functioning.'
		)
		_, shell_execute, show_alert = self._open(
			[error, error], return_value=self._yes()
		)
		self.assertEqual(2, show_alert.call_count)
		self.assertEqual(2, shell_execute.call_count)

	def _open(self, side_effect, return_value=None):
		pane = MagicMock()
		with patch('win32api.ShellExecute', side_effect=side_effect) as shell_execute:
			with patch(
				'core.commands.opening.show_alert', return_value=return_value
			) as show_alert, patch(
				'core.commands.opening.is_shortcut', return_value=False
			):
				_open_local_files_win([self.path], pane)
		return pane, shell_execute, show_alert

	@staticmethod
	def _yes():
		from fman import YES
		return YES

	@staticmethod
	def _no():
		from fman import NO
		return NO

class _ViewerTestCase(TestCase):

	# Every test here needs the same three seams: what the file system says
	# the URL is, which viewer claims it, and whether an alert was shown.
	def setUp(self):
		super().setUp()
		self.viewer = MagicMock()
		self.is_dir = self._patch('is_dir_checked', return_value=False)
		self.viewer_for = self._patch('viewer_for', return_value=self.viewer)
		self.show_alert = self._patch('show_alert')
	def _patch(self, name, **kwargs):
		patcher = patch('core.commands.opening.' + name, **kwargs)
		self.addCleanup(patcher.stop)
		return patcher.start()

# Which viewer claims which file now lives in the registry, and is covered by
# core/tests/test_viewers.py. These tests are about the commands' own job:
# validate, pick the target pane, decide focus, alert when nothing handles it.
class ViewFileTest(_ViewerTestCase):
	def test_viewable_file_opens_its_viewer(self):
		path = _write_temp_file(self, b'hello world')
		ViewFile(FakePane(url=as_url(path)))()
		self.viewer.show.assert_called_once()
		self.show_alert.assert_not_called()

	def test_file_no_viewer_handles_shows_an_alert(self):
		path = _write_temp_file(self, b'MZ\x00\x00binary stuff')
		self.viewer_for.return_value = None
		ViewFile(FakePane(url=as_url(path)))()
		self.show_alert.assert_called_once()

	def test_archive_entry_is_viewed_from_a_local_copy(self):
		local = 'file:///tmp/fman-open-x/README.txt'
		with patch(
				'core.commands.opening._local_copy', return_value=local
		) as local_copy:
			ViewFile(FakePane(url='zip:///a.zip/README.txt'))()
		local_copy.assert_called_once_with('zip:///a.zip/README.txt', 'Viewing')
		self.assertEqual(local, self.viewer.show.call_args.args[1])
		self.show_alert.assert_not_called()

class ViewFileInOtherPaneTest(_ViewerTestCase):
	def test_mounts_in_other_pane_without_stealing_focus(self):
		path = _write_temp_file(self, b'hello world')
		source, target = self._panes(as_url(path), None)
		ViewFileInOtherPane(source)()
		# Mounted into the OTHER pane, and told not to grab keyboard focus so
		# browsing stays in the source pane.
		self.assertIs(target, self.viewer.show.call_args[0][0])
		self.assertFalse(self.viewer.show.call_args.kwargs['focus_view'])
		self.show_alert.assert_not_called()

	def test_single_pane_views_in_place_and_takes_focus(self):
		path = _write_temp_file(self, b'hello world')
		only, = self._panes(as_url(path))
		ViewFileInOtherPane(only)()
		self.assertIs(only, self.viewer.show.call_args[0][0])
		self.assertTrue(self.viewer.show.call_args.kwargs['focus_view'])
		self.show_alert.assert_not_called()

	def test_validation_failure_mounts_nothing(self):
		source, target = self._panes(None, None)  # no file selected
		ViewFileInOtherPane(source)()
		self.show_alert.assert_called_once()
		self.viewer.show.assert_not_called()

	def _panes(self, *urls):
		window = FakeWindow()
		window._panes = [FakePane(window, url) for url in urls]
		return window._panes
