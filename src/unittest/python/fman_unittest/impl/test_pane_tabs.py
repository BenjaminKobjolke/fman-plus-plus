from fman.impl.pane_tabs import PaneTabs, TabState, CLOSED_TABS_LIMIT, tab_settings
from unittest import TestCase

def _tabs(*locations, active=0):
	result = PaneTabs(TabState(locations[0]))
	for location in locations[1:]:
		result.open_after_active(TabState(location))
	result.activate(active)
	return result

def _locations(tabs):
	return [tab.location for tab in tabs.tabs]

class PaneTabsTest(TestCase):
	def test_starts_with_one_active_tab(self):
		tabs = PaneTabs(TabState('file://C:/a'))
		self.assertEqual(1, tabs.count)
		self.assertEqual(0, tabs.active_index)
		self.assertEqual('file://C:/a', tabs.active.location)
		self.assertFalse(tabs.has_closed)
	def test_new_tab_goes_right_of_active_and_becomes_active(self):
		tabs = _tabs('a', 'b', 'c', active=0)
		tabs.open_after_active(TabState('new'))
		self.assertEqual(['a', 'new', 'b', 'c'], _locations(tabs))
		self.assertEqual(1, tabs.active_index)
	def test_close_active_picks_right_neighbour(self):
		tabs = _tabs('a', 'b', 'c', active=1)
		self.assertTrue(tabs.close(1))
		self.assertEqual(['a', 'c'], _locations(tabs))
		self.assertEqual('c', tabs.active.location)
	def test_close_last_active_tab_picks_left_neighbour(self):
		tabs = _tabs('a', 'b', 'c', active=2)
		self.assertTrue(tabs.close(2))
		self.assertEqual('b', tabs.active.location)
	def test_close_before_active_keeps_active_tab(self):
		tabs = _tabs('a', 'b', 'c', active=2)
		tabs.close(0)
		self.assertEqual('c', tabs.active.location)
	def test_close_after_active_keeps_active_tab(self):
		tabs = _tabs('a', 'b', 'c', active=0)
		tabs.close(2)
		self.assertEqual('a', tabs.active.location)
	def test_closing_only_tab_does_nothing(self):
		tabs = PaneTabs(TabState('a'))
		self.assertFalse(tabs.close(0))
		self.assertEqual(['a'], _locations(tabs))
		self.assertFalse(tabs.has_closed)
	def test_last_closed_tracks_newest_entry_and_reopen(self):
		tabs = _tabs('a', 'b', 'c')
		self.assertIsNone(tabs.last_closed)
		tabs.close(2)
		previous = tabs.last_closed
		tabs.close(1)
		newest = tabs.last_closed
		self.assertIsNot(previous, newest)
		self.assertIs(newest, tabs.last_closed)
		tabs.reopen()
		self.assertIs(previous, tabs.last_closed)
		tabs.reopen()
		self.assertIsNone(tabs.last_closed)
	def test_reopen_restores_most_recent_tab_at_old_position(self):
		state = TabState('b', 'b/file.txt', ('b/file.txt',))
		tabs = _tabs('a', 'x', 'c', active=1)
		tabs.set_active_state(state)
		tabs.close(0)
		tabs.close(0)
		self.assertTrue(tabs.reopen())
		self.assertEqual(['b', 'c'], _locations(tabs))
		self.assertEqual(state, tabs.active)
		self.assertTrue(tabs.reopen())
		self.assertEqual(['a', 'b', 'c'], _locations(tabs))
		self.assertEqual(0, tabs.active_index)
		self.assertFalse(tabs.reopen())
	def test_reopen_at_position_past_end_appends(self):
		tabs = _tabs('a', 'b', 'c', active=0)
		tabs.close(2)
		tabs.close(1)
		self.assertTrue(tabs.reopen())
		self.assertEqual(['a', 'b'], _locations(tabs))
		self.assertTrue(tabs.reopen())
		self.assertEqual(['a', 'b', 'c'], _locations(tabs))
	def test_remembers_at_most_limit_closed_tabs(self):
		locations = ['t%d' % i for i in range(CLOSED_TABS_LIMIT + 3)]
		tabs = _tabs('keep', *locations, active=0)
		for _ in locations:
			tabs.close(1)
		reopened = 0
		while tabs.reopen():
			reopened += 1
		self.assertEqual(CLOSED_TABS_LIMIT, reopened)
	def test_step_wraps(self):
		tabs = _tabs('a', 'b', 'c', active=2)
		tabs.step(1)
		self.assertEqual(0, tabs.active_index)
		tabs.step(-1)
		self.assertEqual(2, tabs.active_index)
	def test_activate_out_of_range_raises(self):
		tabs = _tabs('a', 'b')
		with self.assertRaises(IndexError):
			tabs.activate(2)
		with self.assertRaises(IndexError):
			tabs.activate(-1)
	def test_set_active_location_drops_cursor_and_selection(self):
		tabs = PaneTabs(TabState('a', 'a/f', ('a/f',)))
		tabs.set_active_location('b')
		self.assertEqual(TabState('b'), tabs.active)
	def test_set_active_location_keeps_custom_name(self):
		tabs = PaneTabs(TabState('a', name='Work'))
		tabs.set_active_location('b')
		self.assertEqual(TabState('b', name='Work'), tabs.active)
	def test_rename_sets_and_resets_name(self):
		tabs = PaneTabs(TabState('a'))
		tabs.rename(0, '  Work  ')
		self.assertEqual('Work', tabs.active.name)
		tabs.rename(0, '')
		self.assertIsNone(tabs.active.name)
	def test_rename_checks_index(self):
		with self.assertRaises(IndexError):
			PaneTabs(TabState('a')).rename(1, 'Work')
	def test_set_active_location_to_same_folder_keeps_state(self):
		state = TabState('a', 'a/f', ('a/f',))
		tabs = PaneTabs(state)
		tabs.set_active_location('a')
		self.assertEqual(state, tabs.active)
	def test_settings_round_trip(self):
		tabs = _tabs('a', 'b', 'c', active=1)
		restored = PaneTabs.from_settings(
			tabs.to_settings(), tabs.active_index, 'b'
		)
		self.assertEqual(['a', 'b', 'c'], _locations(restored))
		self.assertEqual(1, restored.active_index)
	def test_tab_settings_round_trips_names(self):
		tabs = _tabs('a', 'b', active=1)
		tabs.rename(0, 'Work')
		saved = tab_settings(tabs, 'b')
		self.assertEqual(['Work', None], saved['tab_names'])
		restored = PaneTabs.from_settings(
			saved['tabs'], saved['active_tab'], 'b', saved['tab_names']
		)
		self.assertEqual(['Work', None], [tab.name for tab in restored.tabs])
	def test_old_settings_restore_without_names(self):
		restored = PaneTabs.from_settings(['a', 'b'], 1, 'b')
		self.assertEqual([None, None], [tab.name for tab in restored.tabs])
	def test_malformed_names_are_ignored(self):
		for names in (['Work'], ['Work', 1], 'Work'):
			with self.subTest(names=names):
				restored = PaneTabs.from_settings(['a', 'b'], 1, 'b', names)
				self.assertEqual(['a', 'b'], _locations(restored))
				self.assertEqual([None, None], [tab.name for tab in restored.tabs])
	def test_from_settings_puts_current_location_in_active_tab(self):
		restored = PaneTabs.from_settings(['a', 'b'], 1, 'cmdline')
		self.assertEqual(['a', 'cmdline'], _locations(restored))
		self.assertEqual(1, restored.active_index)
	def test_from_settings_with_bad_data_gives_one_tab(self):
		for locations, active_index in (
			(None, None), ([], 0), (['a', 'b'], 2), (['a'], -1),
			(['a'], 'x'), ('a', 0), (['a', 3], 0), (['a', 'b'], True)
		):
			with self.subTest(locations=locations, active_index=active_index):
				restored = PaneTabs.from_settings(
					locations, active_index, 'current'
				)
				self.assertEqual(['current'], _locations(restored))
				self.assertEqual(0, restored.active_index)
