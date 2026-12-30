from core.commands.rename import CreateDirectory
from fman import DirectoryPane, PLATFORM
from fman.url import as_human_readable
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

_WINDOWS_ONLY = skipUnless(PLATFORM == 'Windows', 'Windows path syntax')


class CreateDirectoryTest(TestCase):
	def test_prompt_starts_empty_on_file(self):
		self._is_dir.return_value = False
		self._pane.get_file_under_cursor.return_value = (
			'file://C:/dir/report.final.txt'
		)
		self._expect_default('')

	def test_prompt_starts_empty_in_empty_folder(self):
		self._expect_default('')

	def test_prompt_starts_empty_when_folder_is_unreadable(self):
		self._is_dir.side_effect = OSError()
		self._pane.get_file_under_cursor.return_value = 'file://C:/dir/a'
		self._expect_default('')

	def test_prompt_starts_with_folder_under_cursor(self):
		self._pane.get_file_under_cursor.return_value = 'file://C:/dir/v1.2'
		self._expect_default('v1.2')

	def test_prompt_prefers_selected_folder(self):
		self._pane.get_selected_files.return_value = ['file://C:/dir/a']
		self._pane.get_file_under_cursor.return_value = 'file://C:/dir/b'
		self._expect_default('a')

	def test_prompt_starts_empty_for_several_selected_folders(self):
		self._pane.get_selected_files.return_value = [
			'file://C:/dir/a', 'file://C:/dir/b'
		]
		self._expect_default('')

	def test_nested_name(self):
		self._create('a/b')
		self._makedirs.assert_called_once_with('file://C:/dir/a/b')
		self._pane.place_cursor_at.assert_called_once_with('file://C:/dir/a')

	@_WINDOWS_ONLY
	def test_absolute_path_below_current_folder(self):
		self._create('C:\\dir\\new')
		self._makedirs.assert_called_once_with('file://C:/dir/new')
		self._pane.place_cursor_at.assert_called_once_with(
			'file://C:/dir/new'
		)

	@_WINDOWS_ONLY
	def test_absolute_path_elsewhere(self):
		self._create('D:\\other\\new')
		self._makedirs.assert_called_once_with('file://D:/other/new')
		self._pane.place_cursor_at.assert_not_called()

	@_WINDOWS_ONLY
	def test_network_path(self):
		self._create('\\\\server\\share\\new')
		self._makedirs.assert_called_once_with('file:////server/share/new')
		self._pane.place_cursor_at.assert_not_called()

	def test_absolute_path_on_other_scheme(self):
		self._pane.get_path.return_value = 'ftp://host/dir'
		self._create('C:/new')
		self._makedirs.assert_called_once_with('ftp://host/dir/C:/new')

	def test_invalid_name_alerts(self):
		self._makedirs.side_effect = OSError('invalid syntax')
		self._create('a?b')
		self._show_alert.assert_called_once()
		message = self._show_alert.call_args[0][0]
		self.assertIn(as_human_readable('file://C:/dir/a?b'), message)
		self.assertIn('invalid syntax', message)
		self._pane.place_cursor_at.assert_not_called()

	def setUp(self):
		super().setUp()
		self._pane = MagicMock(spec=DirectoryPane)
		self._pane.get_path.return_value = 'file://C:/dir'
		self._pane.get_selected_files.return_value = []
		self._pane.get_file_under_cursor.return_value = None
		self._is_dir = self._patch('is_dir')
		self._makedirs = self._patch('makedirs')
		self._show_alert = self._patch('show_alert')

	def _patch(self, name):
		patcher = patch('core.commands.rename.' + name)
		self.addCleanup(patcher.stop)
		return patcher.start()

	def _expect_default(self, default):
		with patch(
			'core.commands.rename.show_input', return_value=None
		) as show_input:
			CreateDirectory(self._pane)()
		show_input.assert_called_once_with('New folder (directory)', default)
		self._makedirs.assert_not_called()

	def _create(self, name):
		with patch('core.commands.rename.show_input', return_value=name):
			CreateDirectory(self._pane)()
