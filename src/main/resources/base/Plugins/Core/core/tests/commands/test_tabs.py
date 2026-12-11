from core.commands.tabs import ActivateTab, CloseTab, NewTab, NextTab, \
	OpenInNewTab, PreviousTab, ReopenClosedTab, RenameTab, ResetTabName
from core.tests.commands import FakePane
from core.undo_history import TabCloseRecord, history
from fman.impl.pane_tabs import PaneTabs, TabState
from unittest import TestCase
from unittest.mock import patch

class _TabsWidget:
	def __init__(self, location):
		self.tabs = PaneTabs(TabState(location))
		self.syncs = 0
	def get_tabs(self):
		return self.tabs
	def sync_tab_bar(self):
		self.syncs += 1

class _TabsPane(FakePane):
	def __init__(self, location, cursor=None, selected=()):
		super().__init__(url=cursor)
		self._widget = _TabsWidget(location)
		self.path = location
		self.selected = list(selected)
		self.missing = set()
	def get_path(self):
		return self.path
	def get_selected_files(self):
		return list(self.selected)
	def set_path(self, path, callback=None):
		self.path = path
		self._url = None
		self.selected = []
		# Like DirectoryPaneWidget._on_location_changed:
		self._widget.tabs.set_active_location(path)
		if callback:
			callback()
	def clear_selection(self):
		self.selected = []
	def select(self, urls):
		self.selected.extend(url for url in urls if url not in self.missing)
	def place_cursor_at(self, url):
		if url in self.missing:
			raise ValueError(url)
		self._url = url
	@property
	def tabs(self):
		return self._widget.tabs

class TabCommandsTest(TestCase):
	def setUp(self):
		history.clear()
	def tearDown(self):
		history.clear()
	def test_close_records_closed_tab_for_undo(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.path = 'file:///b'
		CloseTab(pane)()
		record = history.pop()
		self.assertIsInstance(record, TabCloseRecord)
		self.assertEqual(('file:///b',), record.urls)
		self.assertIs(pane, record.pane)
		self.assertIs(pane.tabs.last_closed, record.closed)
	def test_close_last_tab_does_not_record_undo(self):
		CloseTab(_TabsPane('file:///a'))()
		self.assertIsNone(history.pop())
	def test_rename_tab_uses_prompt_and_index(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		with patch(
			'core.commands.tabs.show_prompt', return_value=('Archive', True)
		) as prompt:
			RenameTab(pane)(index=1)
		self.assertEqual('Archive', pane.tabs.tabs[1].name)
		self.assertEqual(1, pane._widget.syncs)
		prompt.assert_called_once_with(
			'Tab name (leave empty to show the folder name):',
			default='b', selection_start=0
		)

	def test_empty_rename_resets_and_cancel_keeps_name(self):
		pane = _TabsPane('file:///a')
		pane.tabs.rename(0, 'Work')
		with patch('core.commands.tabs.show_prompt', return_value=('', True)):
			RenameTab(pane)()
		self.assertIsNone(pane.tabs.active.name)
		pane.tabs.rename(0, 'Work')
		with patch('core.commands.tabs.show_prompt', return_value=('Other', False)):
			RenameTab(pane)()
		self.assertEqual('Work', pane.tabs.active.name)

	def test_reset_tab_name_visibility(self):
		pane = _TabsPane('file:///a')
		command = ResetTabName(pane)
		self.assertFalse(command.is_visible())
		pane.tabs.rename(0, 'Work')
		self.assertTrue(command.is_visible())
		command()
		self.assertIsNone(pane.tabs.active.name)

	def test_reopen_closed_tab_keeps_its_name(self):
		pane = _TabsPane('file:///a')
		pane.tabs.rename(0, 'Work')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.tabs.activate(0)
		pane.path = 'file:///a'
		CloseTab(pane)()
		ReopenClosedTab(pane)()
		self.assertEqual('Work', pane.tabs.active.name)

	def test_new_tab_duplicates_the_folder_and_becomes_active(self):
		pane = _TabsPane('file:///a', 'file:///a/x')
		pane.tabs.rename(0, 'Work')
		NewTab(pane)()
		self.assertEqual(['file:///a', 'file:///a'], pane.tabs.to_settings())
		self.assertEqual(['Work', None], [tab.name for tab in pane.tabs.tabs])
		self.assertEqual(1, pane.tabs.active_index)
		self.assertEqual('file:///a', pane.path)
		self.assertEqual(1, pane._widget.syncs)
	def test_switching_keeps_cursor_and_selection_per_tab(self):
		pane = _TabsPane('file:///a', 'file:///a/x', ['file:///a/y'])
		pane.tabs.rename(0, 'Work')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.tabs.activate(0)
		NextTab(pane)()
		self.assertEqual('file:///b', pane.path)
		self.assertEqual([], pane.selected)
		pane._url = 'file:///b/z'
		PreviousTab(pane)()
		self.assertEqual('file:///a', pane.path)
		self.assertEqual('Work', pane.tabs.active.name)
		self.assertEqual('file:///a/x', pane.get_file_under_cursor())
		self.assertEqual(['file:///a/y'], pane.selected)
		NextTab(pane)()
		self.assertEqual('file:///b/z', pane.get_file_under_cursor())
	def test_next_tab_wraps(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		NextTab(pane)()
		self.assertEqual(0, pane.tabs.active_index)
		self.assertEqual('file:///a', pane.path)
	def test_files_gone_since_the_switch_are_skipped(self):
		pane = _TabsPane('file:///a', 'file:///a/x', ['file:///a/y'])
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.tabs.activate(0)
		NextTab(pane)()
		pane.missing = {'file:///a/x', 'file:///a/y'}
		PreviousTab(pane)()
		self.assertEqual('file:///a', pane.path)
		self.assertIsNone(pane.get_file_under_cursor())
		self.assertEqual([], pane.selected)
	def test_open_in_new_tab_uses_the_folder_under_the_cursor(self):
		pane = _TabsPane('file:///a', 'file:///a/sub')
		with patch('core.commands.tabs.is_dir_checked', return_value=True):
			OpenInNewTab(pane)()
		self.assertEqual(
			['file:///a', 'file:///a/sub'], pane.tabs.to_settings()
		)
		self.assertEqual('file:///a/sub', pane.path)
		self.assertEqual('file:///a/sub', pane.tabs.tabs[0].file_under_cursor)
	def test_open_in_new_tab_on_a_file_opens_the_current_folder(self):
		pane = _TabsPane('file:///a', 'file:///a/f.txt')
		pane.tabs.rename(0, 'Work')
		with patch('core.commands.tabs.is_dir_checked', return_value=False):
			OpenInNewTab(pane)()
		self.assertEqual(['file:///a', 'file:///a'], pane.tabs.to_settings())
		self.assertEqual(['Work', None], [tab.name for tab in pane.tabs.tabs])
		self.assertEqual('file:///a', pane.path)
	def test_open_in_new_tab_stops_when_the_folder_cannot_be_read(self):
		pane = _TabsPane('file:///a', 'file:///a/sub')
		with patch('core.commands.tabs.is_dir_checked', return_value=None):
			OpenInNewTab(pane)()
		self.assertEqual(1, pane.tabs.count)
	def test_close_on_the_last_tab_does_nothing(self):
		pane = _TabsPane('file:///a')
		CloseTab(pane)()
		self.assertEqual(['file:///a'], pane.tabs.to_settings())
		self.assertEqual('file:///a', pane.path)
	def test_close_active_tab_loads_the_neighbour(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.path = 'file:///b'
		CloseTab(pane)()
		self.assertEqual(['file:///a'], pane.tabs.to_settings())
		self.assertEqual('file:///a', pane.path)
	def test_close_other_tab_by_index_keeps_the_folder(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.path = 'file:///b'
		CloseTab(pane)(index=0)
		self.assertEqual(['file:///b'], pane.tabs.to_settings())
		self.assertEqual('file:///b', pane.path)
		self.assertEqual(1, pane._widget.syncs)
	def test_reopen_loads_the_closed_folder_with_its_cursor(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.path = 'file:///b'
		pane._url = 'file:///b/x'
		CloseTab(pane)()
		ReopenClosedTab(pane)()
		self.assertEqual(['file:///a', 'file:///b'], pane.tabs.to_settings())
		self.assertEqual('file:///b', pane.path)
		self.assertEqual('file:///b/x', pane.get_file_under_cursor())
	def test_activate_tab_switches_to_the_clicked_tab(self):
		pane = _TabsPane('file:///a')
		pane.tabs.open_after_active(TabState('file:///b'))
		pane.tabs.open_after_active(TabState('file:///c'))
		pane.path = 'file:///c'
		ActivateTab(pane)(index=0)
		self.assertEqual(0, pane.tabs.active_index)
		self.assertEqual('file:///a', pane.path)
	def test_activate_the_active_tab_does_not_reload(self):
		pane = _TabsPane('file:///a', 'file:///a/x')
		ActivateTab(pane)(index=0)
		self.assertEqual('file:///a/x', pane.get_file_under_cursor())
		self.assertEqual(0, pane._widget.syncs)
	def test_visibility_rules(self):
		pane = _TabsPane('file:///a')
		self.assertTrue(NewTab(pane).is_visible())
		self.assertTrue(OpenInNewTab(pane).is_visible())
		for command in (CloseTab, NextTab, PreviousTab, ReopenClosedTab):
			self.assertFalse(command(pane).is_visible(), command.__name__)
		self.assertFalse(ActivateTab(pane).is_visible())
		pane.tabs.open_after_active(TabState('file:///b'))
		for command in (CloseTab, NextTab, PreviousTab):
			self.assertTrue(command(pane).is_visible(), command.__name__)
		pane.tabs.close(1)
		self.assertTrue(ReopenClosedTab(pane).is_visible())
