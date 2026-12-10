from core.commands.folder_tree import (
	ResetFolderTreeRoot, SetFolderTreeRoot, ToggleFolderTree,
	ToggleFolderTreeLines, ToggleTreeFollowsCursor,
)
from fman import DirectoryPane, Window
from fman.impl.controller import Controller
from fman.url import as_human_readable
from PyQt5.QtWidgets import QApplication
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch

# The main-thread decorator needs a QApplication instance; keep it alive for
# the duration of these command tests.
_APP = QApplication.instance() or QApplication([])


class ToggleFolderTreeTest(TestCase):
	def test_passes_pane_shortcut_dispatch_to_tree_actions(self):
		pane = MagicMock(spec=DirectoryPane)
		pane.window = MagicMock(spec=Window)
		controller = MagicMock(spec=Controller)
		widget = MagicMock()
		widget._controller = controller
		pane._widget = widget
		pane.window.get_panes.return_value = [pane, MagicMock()]
		with patch('core.commands.folder_tree.begin_new_view'), \
			patch('core.commands.folder_tree.FolderTreeView') as factory, \
			patch(
				'core.commands.folder_tree._is_showing_hidden_files',
				return_value=False
			), \
			patch('core.commands.folder_tree.get_setting', return_value=False), \
			patch('core.commands.folder_tree.rooted_ancestors', return_value=[]):
			ToggleFolderTree(pane)()

		event = object()
		handler = controller.handle_shortcut
		handler.return_value = True
		actions = factory.call_args.args[1]

		self.assertTrue(actions.try_shortcut(event))

		handler.assert_called_once_with(widget, event)
	def test_applies_saved_font_size_to_tree_and_clears_missing_override(self):
		for size in (12, None):
			with self.subTest(size=size):
				pane, view = MagicMock(), MagicMock()
				pane.get_path.return_value = 'file:///current'
				with patch('core.commands.folder_tree.begin_new_view'), \
					patch(
						'core.commands.folder_tree.FolderTreeView',
						return_value=view
					), \
					patch(
						'core.commands.folder_tree._is_showing_hidden_files',
						return_value=False
					), \
					patch(
						'core.commands.folder_tree.get_setting', return_value=False
					), \
					patch(
						'core.commands.folder_tree.get_saved_font_size',
						return_value=size
					), \
					patch(
						'core.commands.folder_tree.rooted_ancestors',
						return_value=['file:///']
					):
					ToggleFolderTree(pane)()

				view.set_font_size.assert_called_once_with(size)

	def test_mounts_tree_and_navigates_opposite_pane(self):
		pane, other = MagicMock(), MagicMock()
		pane.window.get_panes.return_value = [pane, other]
		pane.get_path.return_value = 'file:///current'
		view = MagicMock()
		with patch('core.commands.folder_tree.begin_new_view'), \
			patch(
				'core.commands.folder_tree.FolderTreeView', return_value=view
			) as factory, \
			patch(
				'core.commands.folder_tree._is_showing_hidden_files', return_value=False
			), \
			patch('core.commands.folder_tree.get_setting', return_value=False), \
			patch(
				'core.commands.folder_tree.rooted_ancestors',
				return_value=['file:///', 'file:///current'],
			):
			ToggleFolderTree(pane)()
		pane.mount_widget.assert_called_once_with(view)
		view.open_to.assert_called_once_with(['file:///', 'file:///current'])
		actions = factory.call_args.args[1]
		actions.navigate('file:///chosen')
		other.set_path.assert_called_once_with('file:///chosen')
		actions.switch_panes()
		pane.run_command.assert_called_once_with('switch_panes')
	def test_reads_path_before_mounting_tree(self):
		pane = MagicMock()
		view = MagicMock()
		mounted = False

		def get_path():
			return None if mounted else 'file:///current'

		def mount_widget(widget):
			nonlocal mounted
			mounted = True

		pane.get_path.side_effect = get_path
		pane.mount_widget.side_effect = mount_widget
		with patch('core.commands.folder_tree.begin_new_view'), \
			patch(
				'core.commands.folder_tree.FolderTreeView', return_value=view
			), \
			patch(
				'core.commands.folder_tree._is_showing_hidden_files', return_value=False
			), \
			patch('core.commands.folder_tree.get_setting', return_value=False), \
			patch(
				'core.commands.folder_tree.rooted_ancestors',
				return_value=['file:///', 'file:///current'],
			):
			ToggleFolderTree(pane)()

		view.open_to.assert_called_once_with(['file:///', 'file:///current'])
	def test_single_pane_unmounts_before_navigating(self):
		pane = MagicMock()
		pane.window.get_panes.return_value = [pane]
		view = MagicMock()
		with patch('core.commands.folder_tree.begin_new_view'), \
			patch(
				'core.commands.folder_tree.FolderTreeView', return_value=view
			) as factory, \
			patch(
				'core.commands.folder_tree._is_showing_hidden_files', return_value=False
			), \
			patch('core.commands.folder_tree.get_setting', return_value=False), \
			patch('core.commands.folder_tree.rooted_ancestors', return_value=['file:///']):
			ToggleFolderTree(pane)()
		factory.call_args.args[1].navigate('file:///chosen')
		pane.unmount_widget.assert_called_once_with()
		pane.set_path.assert_called_once_with('file:///chosen')
	def test_cancelled_view_replacement_leaves_pane_unchanged(self):
		pane = MagicMock()
		with patch('core.commands.folder_tree.begin_new_view', return_value=None):
			ToggleFolderTree(pane)()
		pane.mount_widget.assert_not_called()


def _settings_with_root(root):
	return lambda f, key, default=None: root if key == 'tree_root' else False


class ToggleFolderTreeRootTest(TestCase):
	def _open(self, pane, **kwargs):
		view = MagicMock()
		with patch('core.commands.folder_tree.begin_new_view'), \
			patch('core.commands.folder_tree.FolderTreeView', return_value=view), \
			patch(
				'core.commands.folder_tree._is_showing_hidden_files', return_value=False
			), \
			patch(
				'core.commands.folder_tree.get_setting',
				side_effect=_settings_with_root('file:///C:/a')
			):
			ToggleFolderTree(pane)(**kwargs)
		return view
	def test_given_url_opens_tree_from_saved_root_without_reading_pane(self):
		pane = MagicMock()
		view = self._open(pane, url='file:///C:/a/b')
		view.open_to.assert_called_once_with(['file:///C:/a', 'file:///C:/a/b'])
		pane.get_path.assert_not_called()
	def test_without_url_opens_tree_at_pane_path_from_saved_root(self):
		pane = MagicMock()
		pane.get_path.return_value = 'file:///C:/a/b/c'
		view = self._open(pane)
		view.open_to.assert_called_once_with(
			['file:///C:/a', 'file:///C:/a/b', 'file:///C:/a/b/c']
		)


class FolderTreeRootCommandsTest(TestCase):
	class FakeTree:
		pass
	def _run(self, command_class, mounted):
		pane = MagicMock()
		pane.get_path.return_value = 'file:///C:/a/b'
		pane.get_mounted_widget.return_value = self.FakeTree() if mounted else None
		with patch('core.commands.folder_tree._FolderTreeView', self.FakeTree), \
			patch('core.commands.folder_tree.save_setting') as save_setting, \
			patch('core.commands.folder_tree.show_status_message') as show_status:
			command_class(pane)()
		return pane, save_setting, show_status
	def test_set_root_saves_pane_folder_without_tree(self):
		pane, save_setting, show_status = self._run(SetFolderTreeRoot, False)
		save_setting.assert_called_once_with(
			'Core Settings.json', 'tree_root', 'file:///C:/a/b'
		)
		show_status.assert_called_once_with(
			'Folder tree root: ' + as_human_readable('file:///C:/a/b'),
			timeout_secs=3
		)
		pane.run_command.assert_not_called()
		pane.unmount_widget.assert_not_called()
	def test_set_root_reopens_mounted_tree_at_its_folder(self):
		pane, save_setting, _ = self._run(SetFolderTreeRoot, True)
		save_setting.assert_called_once_with(
			'Core Settings.json', 'tree_root', 'file:///C:/a/b'
		)
		self.assertEqual([
			call.unmount_widget(),
			call.run_command('toggle_folder_tree', {'url': 'file:///C:/a/b'}),
		], [c for c in pane.mock_calls if c[0] in ('unmount_widget', 'run_command')])
	def test_reset_root_removes_saved_root(self):
		pane, save_setting, show_status = self._run(ResetFolderTreeRoot, False)
		save_setting.assert_called_once_with('Core Settings.json', 'tree_root', None)
		show_status.assert_called_once_with(
			'Folder tree shows the whole drive', timeout_secs=3
		)
		pane.run_command.assert_not_called()
	def test_reset_root_reopens_mounted_tree_at_its_folder(self):
		pane, _, _ = self._run(ResetFolderTreeRoot, True)
		pane.unmount_widget.assert_called_once_with()
		pane.run_command.assert_called_once_with(
			'toggle_folder_tree', {'url': 'file:///C:/a/b'}
		)


class ToggleFolderTreeGuideLinesTest(TestCase):
	def test_opened_tree_gets_the_saved_guide_lines_setting(self):
		pane = MagicMock()
		view = MagicMock()
		with patch('core.commands.folder_tree.begin_new_view'), \
			patch('core.commands.folder_tree.FolderTreeView', return_value=view), \
			patch(
				'core.commands.folder_tree._is_showing_hidden_files', return_value=False
			), \
			patch(
				'core.commands.folder_tree.get_setting',
				side_effect=lambda f, key, default=None: key == 'folder_tree_lines'
			), \
			patch('core.commands.folder_tree.rooted_ancestors', return_value=['file:///']):
			ToggleFolderTree(pane)()
		view.set_guide_lines.assert_called_once_with(True)


class ToggleTreeFollowsCursorTest(TestCase):
	def test_toggles_saved_setting_and_reports_state(self):
		class FakeTree:
			def __init__(self):
				self.set_follow_cursor = Mock()
		window = MagicMock()
		pane = MagicMock()
		view = FakeTree()
		pane.get_mounted_widget.return_value = view
		window.get_panes.return_value = [pane]
		with patch('core.commands.folder_tree._FolderTreeView', FakeTree), \
			patch('core.commands.folder_tree.get_setting', side_effect=(False, True)), \
			patch('core.commands.folder_tree.save_setting') as save_setting, \
			patch('core.commands.folder_tree.show_status_message') as show_status:
			command = ToggleTreeFollowsCursor(window)
			command()
			command()
		save_setting.assert_has_calls([
			(('Core Settings.json', 'tree_follow_cursor', True),),
			(('Core Settings.json', 'tree_follow_cursor', False),),
		])
		self.assertEqual(2, show_status.call_count)
		view.set_follow_cursor.assert_has_calls([call(True), call(False)])


class ToggleFolderTreeLinesTest(TestCase):
	def test_toggles_saved_setting_and_reports_state(self):
		class FakeTree:
			def __init__(self):
				self.set_guide_lines = Mock()
		window = MagicMock()
		pane = MagicMock()
		view = FakeTree()
		pane.get_mounted_widget.return_value = view
		window.get_panes.return_value = [pane]
		with patch('core.commands.folder_tree._FolderTreeView', FakeTree), \
			patch('core.commands.folder_tree.get_setting', side_effect=(True, False)), \
			patch('core.commands.folder_tree.save_setting') as save_setting, \
			patch('core.commands.folder_tree.show_status_message') as show_status:
			command = ToggleFolderTreeLines(window)
			command()
			command()
		save_setting.assert_has_calls([
			(('Core Settings.json', 'folder_tree_lines', False),),
			(('Core Settings.json', 'folder_tree_lines', True),),
		])
		show_status.assert_has_calls([
			call('Folder tree lines: off', timeout_secs=3),
			call('Folder tree lines: on', timeout_secs=3),
		])
		view.set_guide_lines.assert_has_calls([call(False), call(True)])
