from fman.impl import incognito
from fman.impl.pane_tabs import ACTIVE_TAB_KEY, PaneTabs, TAB_NAMES_KEY, TABS_KEY, \
	TabState
from fman.impl.session import SessionManager
from unittest.mock import patch
from unittest import TestCase


class SessionManagerCloseTest(TestCase):
	def setUp(self):
		self.addCleanup(incognito.set_incognito, False)
		self.settings = _Settings({
			'panes': [{'location': 'file://C:/before', 'col_widths': [100]}]
		})
		self.manager = SessionManager(self.settings, None, None, '1.2.3')
		self.window = _MainWindow([_Pane('file://C:/after', [200])])

	def test_saves_panes_when_not_incognito(self):
		incognito.set_incognito(False)

		self.manager.on_close(self.window)

		self.assertEqual(
			[{'location': 'file://C:/after', 'col_widths': [200], 'hidden': True,
			  'compact_view': False, 'thumbnail_view': False,
			  'miller_columns': None, 'miller_active_column': None,
			  TABS_KEY: ['file://C:/after'], TAB_NAMES_KEY: [None], ACTIVE_TAB_KEY: 0}],
			self.settings['panes'])
		self._assert_window_settings_saved()
	def test_saves_compact_view_for_each_pane(self):
		pane = _Pane('file://C:/after', [200], compact_view=True)
		window = _MainWindow([pane])
		incognito.set_incognito(False)

		self.manager.on_close(window)

		self.assertEqual(True, self.settings['panes'][0]['compact_view'])
		self.assertFalse(self.settings['panes'][0]['thumbnail_view'])

	def test_saves_thumbnail_view_for_each_pane(self):
		pane = _Pane('file://C:/after', [200], thumbnail_view=True)
		window = _MainWindow([pane])
		incognito.set_incognito(False)

		self.manager.on_close(window)

		self.assertTrue(self.settings['panes'][0]['thumbnail_view'])
		self.assertFalse(self.settings['panes'][0]['compact_view'])

	def test_saves_remembered_panes_but_current_column_widths_when_incognito(self):
		incognito.remember_pane_states([
			incognito.PaneState('file://C:/snapshot', 'file://C:/snapshot/file.txt')
		])
		incognito.set_incognito(True)

		self.manager.on_close(self.window)

		self.assertEqual(
			[{'location': 'file://C:/snapshot', 'col_widths': [200], 'hidden': True,
			  'compact_view': False, 'thumbnail_view': False,
			  'miller_columns': None, 'miller_active_column': None,
			  TABS_KEY: ['file://C:/snapshot'], TAB_NAMES_KEY: [None],
			  ACTIVE_TAB_KEY: 0}],
			self.settings['panes'])
		self._assert_window_settings_saved()

	def test_saves_miller_columns_for_each_pane(self):
		pane = _Pane('file://C:/a/b', [200])
		pane.miller_columns = (['file://C:/a', 'file://C:/a/b'], 1)
		incognito.set_incognito(False)

		self.manager.on_close(_MainWindow([pane]))

		saved = self.settings['panes'][0]
		self.assertEqual(['file://C:/a', 'file://C:/a/b'], saved['miller_columns'])
		self.assertEqual(1, saved['miller_active_column'])

	def test_incognito_saves_only_the_remembered_miller_folder(self):
		self.window.get_panes()[0].miller_columns = (
			['file://C:/private', 'file://C:/private/deeper'], 1
		)
		incognito.remember_pane_states([
			incognito.PaneState('file://C:/snapshot', 'file://C:/snapshot/file.txt')
		])
		incognito.set_incognito(True)

		self.manager.on_close(self.window)

		saved = self.settings['panes'][0]
		self.assertEqual(['file://C:/snapshot'], saved['miller_columns'])
		self.assertEqual(0, saved['miller_active_column'])

	def test_saves_tabs_and_active_tab_for_each_pane(self):
		pane = self.window.get_panes()[0]
		pane.tabs.open_after_active(TabState('file://C:/second'))
		pane.tabs.activate(0)
		incognito.set_incognito(False)

		self.manager.on_close(self.window)

		saved = self.settings['panes'][0]
		self.assertEqual(['file://C:/after', 'file://C:/second'], saved[TABS_KEY])
		self.assertEqual(0, saved[ACTIVE_TAB_KEY])
		self.assertEqual([None, None], saved[TAB_NAMES_KEY])
	def test_saves_and_restores_tab_names(self):
		pane = self.window.get_panes()[0]
		pane.tabs.rename(0, 'Work')
		incognito.set_incognito(False)
		self.manager.on_close(self.window)
		settings = self.settings['panes'][0]
		self.assertEqual(['Work'], settings[TAB_NAMES_KEY])
		restored = _StartupPane()
		settings.pop('col_widths')
		with patch.object(self.manager, 'open_path_in_pane'):
			self.manager._init_pane(restored, None, settings)
		self.assertEqual('Work', restored._widget.tabs.active.name)

	def test_incognito_saves_the_snapshot_tabs_not_the_live_ones(self):
		self.window.get_panes()[0].tabs.open_after_active(
			TabState('file://C:/private')
		)
		incognito.remember_pane_states([incognito.PaneState(
			'file://C:/snapshot', None,
			{TABS_KEY: ['file://C:/one', 'file://C:/snapshot'],
			 TAB_NAMES_KEY: [None, None], ACTIVE_TAB_KEY: 1}
		)])
		incognito.set_incognito(True)

		self.manager.on_close(self.window)

		saved = self.settings['panes'][0]
		self.assertEqual(
			['file://C:/one', 'file://C:/snapshot'], saved[TABS_KEY])
		self.assertEqual(1, saved[ACTIVE_TAB_KEY])

	def test_preserves_previous_panes_when_incognito_has_no_snapshot(self):
		previous_panes = self.settings['panes']
		incognito.set_incognito(True)

		self.manager.on_close(self.window)

		self.assertIs(previous_panes, self.settings['panes'])
		self._assert_window_settings_saved()

	def _assert_window_settings_saved(self):
		self.assertEqual('Z2VvbWV0cnk=', self.settings['window_geometry'])
		self.assertEqual('c3RhdGU=', self.settings['window_state'])
		self.assertEqual('1.2.3', self.settings['fman_version'])
		self.assertEqual(1, self.settings.flush_count)

class SessionManagerShowTest(TestCase):
	def test_restores_saved_compact_pane(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		with patch.object(manager, 'open_path_in_pane'):
			manager._init_pane(pane, None, {'compact_view': True})
		self.assertTrue(pane._widget.compact_view)
	def test_restores_saved_thumbnail_pane_exclusively(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		with patch.object(manager, 'open_path_in_pane'):
			manager._init_pane(pane, None, {
				'compact_view': True, 'thumbnail_view': True
			})
		self.assertTrue(pane._widget.thumbnail_view)
		self.assertFalse(pane._widget.compact_view)
	def test_restores_saved_miller_columns_from_their_root(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		with patch.object(manager, 'open_path_in_pane') as open_path:
			manager._init_pane(pane, None, {
				'location': 'C:/a/b',
				'miller_columns': ['C:/a', 'C:/a/b'], 'miller_active_column': 1
			})
		self.assertEqual((['C:/a', 'C:/a/b'], 1), pane._widget.restored_miller)
		self.assertEqual('C:/a', open_path.call_args[0][1])
	def test_cmdline_path_keeps_miller_mode_but_not_its_columns(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		with patch.object(manager, 'open_path_in_pane') as open_path:
			manager._init_pane(pane, 'C:/cmdline', {
				'miller_columns': ['C:/a', 'C:/a/b'], 'miller_active_column': 1
			})
		self.assertIsNone(pane._widget.restored_miller)
		self.assertTrue(pane._widget.miller_view)
		self.assertTrue(open_path.call_args[0][1].endswith('cmdline'))
	def test_old_session_without_view_mode_keeps_detail_pane(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		pane._widget.compact_view = True
		with patch.object(manager, 'open_path_in_pane'):
			manager._init_pane(pane, None, {})
		self.assertFalse(pane._widget.compact_view)
	def test_restores_saved_tabs_with_the_active_one(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		with patch.object(manager, 'open_path_in_pane'):
			manager._init_pane(pane, None, {
				'location': 'file://C:/b',
				TABS_KEY: ['file://C:/a', 'file://C:/b', 'file://C:/c'],
				ACTIVE_TAB_KEY: 1
			})
		tabs = pane._widget.tabs
		self.assertEqual(
			['file://C:/a', 'file://C:/b', 'file://C:/c'], tabs.to_settings())
		self.assertEqual(1, tabs.active_index)
	def test_old_session_without_tabs_gives_one_tab(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		with patch.object(manager, 'open_path_in_pane'):
			manager._init_pane(pane, None, {'location': 'file://C:/b'})
		self.assertEqual(['file://C:/b'], pane._widget.tabs.to_settings())
	def test_cmdline_path_replaces_only_the_active_tab(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		pane = _StartupPane()
		with patch.object(manager, 'open_path_in_pane'):
			manager._init_pane(pane, 'C:/cmdline', {
				'location': 'file://C:/b',
				TABS_KEY: ['file://C:/a', 'file://C:/b'], ACTIVE_TAB_KEY: 1
			})
		locations = pane._widget.tabs.to_settings()
		self.assertEqual('file://C:/a', locations[0])
		self.assertTrue(locations[1].endswith('cmdline'))
	def test_hidden_startup_initializes_panes_without_showing_window(self):
		settings = _Settings({'window_geometry': 'Z2VvbWV0cnk='})
		manager = SessionManager(settings, None, None, '1.2.3')
		window = _StartupWindow()
		thread = _Thread()

		with patch('fman.impl.session.Thread', return_value=thread) as thread_type:
			manager.show_main_window(window, hidden=True)

		self.assertEqual(['restore'], window._widget.calls)
		self.assertEqual(2, len(window.panes))
		thread_type.assert_called_once()
		self.assertTrue(thread.started)
	def test_restores_saved_hidden_pane(self):
		settings = _Settings({'panes': [{'hidden': False}, {'hidden': True}]})
		manager = SessionManager(settings, None, None, '1.2.3')
		window = _StartupWindow()
		with patch('fman.impl.session.Thread', return_value=_Thread()):
			manager.show_main_window(window, hidden=True)
		self.assertEqual(
			[True, False], [pane._widget.isVisible for pane in window.panes])
	def test_single_pane_hides_default_second_pane(self):
		manager = SessionManager(_Settings({}), None, None, '1.2.3')
		window = _StartupWindow()
		with patch('fman.impl.session.Thread', return_value=_Thread()):
			manager.show_main_window(window, hidden=True, single_pane=True)
		self.assertEqual(
			[True, False], [pane._widget.isVisible for pane in window.panes])
	def test_single_pane_keeps_existing_saved_visibility(self):
		settings = _Settings({'panes': [{'hidden': True}, {'hidden': False}]})
		manager = SessionManager(settings, None, None, '1.2.3')
		window = _StartupWindow()
		with patch('fman.impl.session.Thread', return_value=_Thread()):
			manager.show_main_window(window, hidden=True, single_pane=True)
		self.assertEqual(
			[False, True], [pane._widget.isVisible for pane in window.panes])
	def test_all_hidden_saved_panes_leave_every_pane_visible(self):
		settings = _Settings({'panes': [{'hidden': True}, {'hidden': True}]})
		manager = SessionManager(settings, None, None, '1.2.3')
		window = _StartupWindow()
		with patch('fman.impl.session.Thread', return_value=_Thread()):
			manager.show_main_window(window, hidden=True)
		self.assertEqual(
			[True, True], [pane._widget.isVisible for pane in window.panes])


class _Settings(dict):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.flush_count = 0
	def flush(self):
		self.flush_count += 1


class _MainWindow:
	def __init__(self, panes):
		self._panes = panes
	def saveGeometry(self):
		return b'geometry'
	def saveState(self, version):
		return b'state'
	def get_panes(self):
		return self._panes


class _Pane:
	def __init__(self, location, col_widths, compact_view=False,
			 thumbnail_view=False):
		self._location = location
		self._col_widths = col_widths
		self.hidden = True
		self.compact_view = compact_view
		self.thumbnail_view = thumbnail_view
		self.miller_columns = None
		self.tabs = PaneTabs(TabState(location))
	def get_tabs(self):
		return self.tabs
	def get_location(self):
		return self._location
	def get_column_widths(self):
		return self._col_widths
	def isHidden(self):
		return self.hidden
	def is_compact_view(self):
		return self.compact_view
	def is_thumbnail_view(self):
		return self.thumbnail_view
	def get_miller_columns(self):
		return self.miller_columns

class _StartupWindow:
	def __init__(self):
		self._widget = _StartupWidget()
		self.panes = []
	def add_pane(self):
		pane = _StartupPane()
		self.panes.append(pane)
		return pane

class _StartupWidget:
	def __init__(self):
		self.calls = []
	def restoreGeometry(self, geometry):
		self.calls.append('restore')
	def show_status_message(self, message, timeout_secs):
		pass
	def show(self):
		self.calls.append('show')
	def showMaximized(self):
		self.calls.append('maximize')

class _StartupPane:
	def __init__(self):
		self._widget = _VisibilityWidget()

class _VisibilityWidget:
	def __init__(self, hidden=False, compact_view=False, thumbnail_view=False):
		self.hidden = hidden
		self.isVisible = not hidden
		self.compact_view = compact_view
		self.thumbnail_view = thumbnail_view
		self.miller_view = False
		self.restored_miller = None
		self.tabs = None
	def set_tabs(self, tabs):
		self.tabs = tabs
	def isHidden(self):
		return self.hidden
	def is_compact_view(self):
		return self.compact_view
	def set_compact_view(self, compact_view):
		self.compact_view = compact_view
		if compact_view:
			self.thumbnail_view = False
	def is_thumbnail_view(self):
		return self.thumbnail_view
	def set_thumbnail_view(self, thumbnail_view):
		self.thumbnail_view = thumbnail_view
		if thumbnail_view:
			self.compact_view = False
	def set_miller_columns_view(self, on):
		self.miller_view = on
	def restore_miller_columns(self, urls, active_index):
		self.miller_view = True
		self.restored_miller = (urls, active_index)
	def setVisible(self, visible):
		self.hidden = not visible
		self.isVisible = visible

class _Thread:
	def __init__(self):
		self.started = False
	def start(self):
		self.started = True
