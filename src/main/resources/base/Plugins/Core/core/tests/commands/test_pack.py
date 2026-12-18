from core.commands.pack import _suggest_archive_name, PackHere, PackWithPassword, _Pack
from core.fs import archive_password
from fman import Task, YES
from fman.url import as_human_readable
from unittest import TestCase
from unittest.mock import DEFAULT, MagicMock, patch


class PackTaskTest(TestCase):

	def test_notifies_archive_folder_when_done(self):
		with patch('core.commands.pack.prepare_copy', return_value=[]), \
			patch('core.commands.pack.notify_file_changed', create=True) as notify:
			_Pack(['file://C:/src/a.txt'], '7z://C:/dest/b.7z')()
		notify.assert_called_once_with('file://C:/dest')

	def test_notifies_archive_folder_when_canceled(self):
		with patch('core.commands.pack.prepare_copy', return_value=[MagicMock()]), \
			patch('core.commands.pack.notify_file_changed', create=True) as notify, \
			patch.object(Task, 'check_canceled', side_effect=Task.Canceled):
			with self.assertRaises(Task.Canceled):
				_Pack(['file://C:/src/a.txt'], 'zip://C:/dest/a.zip')()
		notify.assert_called_once_with('file://C:/dest')

class SuggestArchiveNameTest(TestCase):

	"""
	The name Pack suggests when several files are chosen: the pane's directory.
	A drive root has no directory name - 'C:.zip' is not a valid file name.
	"""

	def test_drive_root(self):
		self.assertEqual('C.zip', _suggest_archive_name('file://C:'))
	def test_drive_root_with_trailing_slash(self):
		self.assertEqual('C.zip', _suggest_archive_name('file://C:/'))
	def test_directory(self):
		self.assertEqual('reports.zip', _suggest_archive_name('file://C:/reports'))
	def test_directory_with_trailing_slash(self):
		self.assertEqual(
			'reports.zip', _suggest_archive_name('file://C:/reports/')
		)
	def test_network_share(self):
		self.assertEqual(
			'share.zip', _suggest_archive_name('file:////server/share')
		)
	def test_unix_root(self):
		self.assertEqual('archive.zip', _suggest_archive_name('file:///'))
	def test_nameless_root(self):
		self.assertEqual('archive.zip', _suggest_archive_name('drives://'))
	def test_directory_inside_archive(self):
		self.assertEqual(
			'folder.zip', _suggest_archive_name('zip://C:/source.zip/folder')
		)


class PackHereTest(TestCase):
	def setUp(self):
		self.pane = MagicMock()
		self.pane.get_path.return_value = 'file://C:/source'
		self.pane.get_file_under_cursor.return_value = 'file://C:/source/a.txt'
		self.command = PackHere(self.pane)
		self.patches = patch.multiple(
			'core.commands.pack',
			_get_handler_for_archive=DEFAULT,
			chosen_files=DEFAULT,
			get_opposite_pane=DEFAULT,
			show_input=DEFAULT,
			show_alert=DEFAULT,
			resolve=DEFAULT,
			mkdir=DEFAULT,
			submit_task=DEFAULT,
		)
		self.mocks = self.patches.start()
		self.mocks['_get_handler_for_archive'].return_value = 'zip://'
		self.mocks['resolve'].side_effect = lambda url: url
		self.mocks['chosen_files'].return_value = ['file://C:/source/a.txt']
		self.mocks['show_input'].return_value = 'file://C:/source/a.zip'
	def tearDown(self):
		self.patches.stop()
	def _native(self, name):
		# What the prompt shows and the user types is the platform's own path
		# syntax: C:\source\a.zip on Windows, C:/source/a.zip elsewhere.
		return as_human_readable(self.pane.get_path() + '/' + name)
	def test_single_file_suggests_archive_in_active_pane(self):
		self.command()
		self.assertEqual(
			self._native('a.zip'),
			self.mocks['show_input'].call_args.args[1]
		)
		self.mocks['get_opposite_pane'].assert_not_called()
	def test_multiple_files_suggest_archive_in_active_pane(self):
		self.mocks['chosen_files'].return_value = [
			'file://C:/source/a.txt', 'file://C:/source/b.txt'
		]
		self.mocks['show_input'].return_value = self._native('source.zip')
		self.command()
		self.assertEqual(
			self._native('source.zip'),
			self.mocks['show_input'].call_args.args[1]
		)
		self.mocks['get_opposite_pane'].assert_not_called()
	def test_unsupported_extension_reopens_input_with_extension_selected(self):
		self.mocks['_get_handler_for_archive'].side_effect = [None, 'zip://']
		self.mocks['show_input'].side_effect = [
			r'C:\source\a.7zip', r'C:\source\a.zip'
		]
		self.command()
		self.assertIn('.7zip', self.mocks['show_alert'].call_args.args[0])
		retry = self.mocks['show_input'].call_args_list[1].args
		self.assertEqual((r'C:\source\a.7zip', 11, 16), retry[1:4])
		self.mocks['submit_task'].assert_called_once()
	def test_cancel_after_unsupported_extension_packs_nothing(self):
		self.mocks['_get_handler_for_archive'].return_value = None
		self.mocks['show_input'].side_effect = [self._native('a'), None]
		self.command()
		self.assertIn("'a'", self.mocks['show_alert'].call_args.args[0])
		retry = self.mocks['show_input'].call_args_list[1].args
		self.assertEqual((self._native('a'), 11, 11), retry[1:4])
		self.mocks['submit_task'].assert_not_called()
	def test_aliases(self):
		self.assertEqual(('Pack here', 'Compress here'), PackHere.aliases)


class PackWithPasswordTest(TestCase):
	def setUp(self):
		archive_password.clear()
		self.pane = MagicMock()
		self.pane.get_path.return_value = 'file://C:/source'
		self.pane.get_file_under_cursor.return_value = 'file://C:/source/a.txt'
		self.command = PackWithPassword(self.pane)
		self.patches = patch.multiple(
			'core.commands.pack',
			_get_handler_for_archive=DEFAULT,
			chosen_files=DEFAULT,
			get_opposite_pane=DEFAULT,
			show_input=DEFAULT,
			show_alert=DEFAULT,
			resolve=DEFAULT,
			mkdir=DEFAULT,
			submit_task=DEFAULT,
		)
		self.mocks = self.patches.start()
		self.mocks['_get_handler_for_archive'].return_value = '7z://'
		self.mocks['resolve'].side_effect = lambda url: url
		self.mocks['chosen_files'].return_value = ['file://C:/source/a.txt']
		self.mocks['show_alert'].return_value = YES
		self.mocks['get_opposite_pane'].return_value.get_path.return_value = \
			'file://C:/dest'
		self.mocks['show_input'].side_effect = [
			'file://C:/dest/archive.7z', 'secret', 'secret',
		]
	def tearDown(self):
		self.patches.stop()
		archive_password.clear()
	def _run(self, destination, password='secret', confirmation='secret'):
		self.mocks['show_input'].side_effect = [
			destination, password, confirmation
		]
		self.command()
	def test_mismatched_passwords_abort_packing(self):
		self._run('file://C:/dest/archive.7z', confirmation='different')
		self.mocks['show_alert'].assert_called_once()
		self.mocks['mkdir'].assert_not_called()
		self.mocks['submit_task'].assert_not_called()
	def test_tar_is_refused(self):
		self._run('file://C:/dest/archive.tar')
		self.mocks['show_alert'].assert_called_once()
		self.mocks['mkdir'].assert_not_called()
		self.mocks['submit_task'].assert_not_called()
	def test_non_ascii_zip_is_refused(self):
		self._run('file://C:/dest/archive.zip', password='café', confirmation='café')
		self.mocks['show_alert'].assert_called_once()
		self.mocks['mkdir'].assert_not_called()
		self.mocks['submit_task'].assert_not_called()
	def test_non_ascii_7z_password_is_remembered(self):
		self._run('file://C:/dest/archive.7z', password='café', confirmation='café')
		self.mocks['mkdir'].assert_called_once_with('7z://C:/dest/archive.7z')
		self.mocks['submit_task'].assert_called_once()
		self.assertEqual(
			'café', archive_password.get_password('C:/dest/archive.7z')
		)
		self.assertTrue(all(
			call.kwargs.get('password') is True
			for call in self.mocks['show_input'].call_args_list[1:]
		))
	def test_network_destination_is_resolved_before_archive_creation(self):
		self.pane.get_path.return_value = 'network://server/share'
		self.mocks['show_input'].side_effect = [
			'network://server/share/a.zip', 'secret', 'secret'
		]
		self.mocks['_get_handler_for_archive'].return_value = 'zip://'
		self.mocks['resolve'].side_effect = lambda url: \
			'file:////server/share' if url == 'network://server/share' else url
		self.command()
		self.mocks['mkdir'].assert_called_once_with(
			'zip:////server/share/a.zip'
		)
	def test_unsupported_destination_filesystem_is_refused(self):
		self.mocks['resolve'].side_effect = None
		self.mocks['resolve'].return_value = 'ftp://host/dir'
		self._assert_refused_and_reopened_with_folder_selected()
	def test_missing_destination_folder_is_refused(self):
		self.mocks['resolve'].side_effect = FileNotFoundError
		self._assert_refused_and_reopened_with_folder_selected()
	def _assert_refused_and_reopened_with_folder_selected(self):
		self.mocks['show_input'].side_effect = ['file://C:/dest/archive.7z', None]
		self.command()
		self.mocks['show_alert'].assert_called_once()
		retry = self.mocks['show_input'].call_args_list[1].args
		self.assertEqual(('file://C:/dest/archive.7z', 0, 15), retry[1:4])
		self.mocks['mkdir'].assert_not_called()
		self.mocks['submit_task'].assert_not_called()
	def test_canceling_password_prompt_stops_packing(self):
		self.mocks['show_input'].side_effect = [
			'file://C:/dest/archive.7z', None
		]
		self.command()
		self.mocks['mkdir'].assert_not_called()
		self.mocks['submit_task'].assert_not_called()
