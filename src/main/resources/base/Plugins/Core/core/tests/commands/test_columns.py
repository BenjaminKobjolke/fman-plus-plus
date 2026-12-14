from core.commands.columns import (
	_apply_column_visibility, _get_hidden_flags, SortByColumn, ToggleCommentColumn,
	ToggleColumn, ToggleFixedColumnWidths,
)
from unittest import TestCase
from unittest.mock import Mock, call, patch

class GetHiddenFlagsTest(TestCase):
	def test_comment_column_is_hidden_without_comments_and_shown_with_comments(self):
		columns = ['core.Name', 'core.file_columns.Comment']
		with patch('core.commands.columns.has_comments', return_value=False):
			self.assertEqual([False, True], _get_hidden_flags(columns, 'file:///empty'))
		with patch('core.commands.columns.has_comments', return_value=True):
			self.assertEqual([False, False], _get_hidden_flags(columns, 'file:///notes'))

	def test_hides_size_and_modified_columns(self):
		with patch('core.column_visibility.get_setting', return_value=True):
			flags = _get_hidden_flags(
				['core.Name', 'core.Size', 'core.Modified'], 'file:///folder'
			)
		self.assertEqual([False, True, True], flags)

	def test_does_not_hide_columns_unique_to_drives_view(self):
		columns = [
			'core.fs.local.windows.drives.DriveName',
			'core.fs.local.windows.drives.DriveSize',
			'core.fs.local.windows.drives.DriveFree',
		]
		with patch(
			'core.column_visibility.get_setting',
			side_effect=lambda _file, key, default: (
				True if key != 'hidden_columns' else []
			),
		):
			flags = _get_hidden_flags(columns, 'file:///folder')
		self.assertEqual([False, False, False], flags)

	def test_plugin_column_can_be_hidden_but_column_zero_stays_visible(self):
		with patch(
			'core.column_visibility.get_setting',
			side_effect=lambda _file, key, default: ['plugin.Status']
			if key == 'hidden_columns' else default,
		):
			flags = _get_hidden_flags(
				['plugin.Name', 'plugin.Status'], 'file:///folder'
			)
		self.assertEqual([False, True], flags)

class _SortPane:
	def __init__(self, sort_column):
		self._sort_column = sort_column
		self.set_sort_column = Mock()
	def get_columns(self):
		return ['core.Name', 'core.Size', 'core.Modified']
	def get_path(self): return 'file:///folder'
	def get_sort_column(self): return self._sort_column, True

class SortByColumnTest(TestCase):
	def test_quicksearch_lists_all_columns_and_preselects_current_one(self):
		pane = _SortPane('core.Modified')
		with patch(
			'core.commands.columns._get_hidden_flags',
			return_value=[False, False, True],
		), patch(
			'core.commands.columns.show_quicksearch', return_value=None
		) as quicksearch:
			SortByColumn(pane)()
		get_items = quicksearch.call_args.args[0]
		self.assertEqual(2, quicksearch.call_args.kwargs['item'])
		self.assertEqual(
			['core.Name', 'core.Size', 'core.Modified'],
			[item.value for item in get_items('')]
		)

	def test_column_index_sorts_by_hidden_column(self):
		pane = _SortPane('core.Name')
		with patch(
			'core.commands.columns._get_hidden_flags',
			return_value=[False, True, True],
		):
			SortByColumn(pane)(column_index=2)
		pane.set_sort_column.assert_called_once_with('core.Modified', True)

def _file_view(location, columns):
	view = Mock()
	view.model.return_value.get_location.return_value = location
	view.model.return_value.get_columns.return_value = [
		Mock(get_qualified_name=Mock(return_value=name)) for name in columns
	]
	return view

class ApplyColumnVisibilityTest(TestCase):
	def test_uses_each_views_folder_for_comment_visibility(self):
		pane = Mock()
		columns = ['core.Name', 'core.file_columns.Comment']
		pane._widget._file_view = _file_view('file:///folder', columns)
		pane._widget._view_mode.miller_child_columns.return_value = ()
		with patch(
			'core.commands.columns._get_hidden_flags', return_value=[False, True]
		) as get_hidden_flags:
			_apply_column_visibility.__wrapped__(pane)
		get_hidden_flags.assert_called_once_with(columns, 'file:///folder')
		pane._widget._file_view.setColumnHidden.assert_has_calls([
			call(0, False), call(1, True)
		])

	def test_applies_to_miller_child_columns(self):
		pane = Mock()
		columns = ['core.Name', 'core.Size']
		root = _file_view('file:///a', columns)
		child = _file_view('file:///a/b', columns)
		pane._widget._file_view = root
		pane._widget._view_mode.miller_child_columns.return_value = (child,)
		with patch(
			'core.commands.columns._get_hidden_flags', return_value=[False, True]
		) as get_hidden_flags:
			_apply_column_visibility.__wrapped__(pane)
		get_hidden_flags.assert_has_calls([
			call(columns, 'file:///a'), call(columns, 'file:///a/b')
		])
		for view in (root, child):
			view.setColumnHidden.assert_has_calls([call(0, False), call(1, True)])
			view.resizeColumnsToContents.assert_called_once_with()

class ToggleFixedColumnWidthsTest(TestCase):
	def test_toggles_setting_and_reapplies_visibility_to_every_pane(self):
		panes = [object(), object()]
		window = Mock()
		window.get_panes.return_value = panes
		command = ToggleFixedColumnWidths(Mock(window=window))
		with patch(
			'core.commands.columns.get_setting', side_effect=[True, False]
		), patch('core.commands.columns.save_setting') as save_setting, patch(
			'core.commands.columns._apply_column_visibility'
		) as apply_visibility:
			command()
			command()

		self.assertEqual([
			call('Core Settings.json', 'fit_name_column', False),
			call('Core Settings.json', 'fit_name_column', True),
		], save_setting.call_args_list)
		self.assertEqual(
			[call(pane) for pane in panes] * 2,
			apply_visibility.call_args_list,
		)

class ToggleCommentColumnTest(TestCase):
	def test_toggles_comment_setting(self):
		window = Mock()
		pane = Mock(window=window)
		window.get_panes.return_value = []
		with patch(
			'core.commands.columns.is_column_hidden', side_effect=[False, True]
		), patch('core.commands.columns.set_column_hidden') as set_hidden, patch(
			'core.panes.reload_panes'
		):
			ToggleCommentColumn(pane)()
		self.assertEqual(
			call('core.file_columns.Comment', True), set_hidden.call_args,
		)

class ToggleColumnTest(TestCase):
	def test_toggles_plugin_column_in_hidden_columns(self):
		settings = {'hidden_columns': []}
		window = Mock()
		window.get_panes.return_value = []
		pane = Mock(window=window)

		def get_setting(_file, key, default):
			return settings.get(key, default)

		def save_setting(_file, key, value):
			settings[key] = value

		with patch('core.column_visibility.get_setting', side_effect=get_setting), \
			patch('core.column_visibility.save_setting', side_effect=save_setting), \
			patch('core.commands.columns._apply_column_visibility'), \
			patch('core.panes.reload_panes'):
			command = ToggleColumn(pane)
			command('ftpclient.columns.Permissions')
			self.assertEqual(
				['ftpclient.columns.Permissions'], settings['hidden_columns']
			)
			command('ftpclient.columns.Permissions')
		self.assertEqual([], settings['hidden_columns'])

	def test_toggles_builtin_size_setting(self):
		window = Mock()
		window.get_panes.return_value = []
		pane = Mock(window=window)
		settings = {}

		def get_setting(_file, key, default):
			return settings.get(key, default)

		def save_setting(_file, key, value):
			settings[key] = value

		with patch('core.column_visibility.get_setting', side_effect=get_setting), \
			patch('core.column_visibility.save_setting', side_effect=save_setting), \
			patch('core.commands.columns._apply_column_visibility'), \
			patch('core.panes.reload_panes'):
			command = ToggleColumn(pane)
			command('core.Size')
			self.assertTrue(settings['hide_size_column'])
			command('core.Size')
		self.assertFalse(settings['hide_size_column'])

	def test_is_hidden_from_command_palette(self):
		self.assertFalse(ToggleColumn(Mock()).is_visible())
