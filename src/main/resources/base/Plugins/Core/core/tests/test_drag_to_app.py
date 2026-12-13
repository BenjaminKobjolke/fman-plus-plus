import os
import sys
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fbs_runtime.platform import is_windows
from fman import QuicksearchItem

from core.commands.drag_to_app import (
	_BUNDLED_WINDROP,
	DragToLastUsedApp,
	_Window,
	_choose_target,
	_enumerate_windows,
	_find_windrop,
	_local_paths,
	_pick_targets,
	_windrop_command,
)


class FindWindropTest(TestCase):
	def _find(self, setting, existing):
		with patch('core.commands.drag_to_app.get_setting',
		           return_value=setting), \
		     patch('core.commands.drag_to_app.os.path.isfile',
		           side_effect=lambda path: path in existing):
			return _find_windrop()

	def test_setting_wins_over_bundled(self):
		self.assertEqual(
			r'C:\tools\windrop.exe',
			self._find(r'C:\tools\windrop.exe',
			           {r'C:\tools\windrop.exe', _BUNDLED_WINDROP})
		)

	def test_falls_back_to_bundled(self):
		self.assertEqual(_BUNDLED_WINDROP, self._find(None, {_BUNDLED_WINDROP}))

	def test_ignores_setting_that_points_nowhere(self):
		self.assertEqual(
			_BUNDLED_WINDROP,
			self._find(r'C:\gone\windrop.exe', {_BUNDLED_WINDROP})
		)

	def test_none_when_missing(self):
		self.assertIsNone(self._find(None, set()))

	def test_bundled_exe_is_shipped(self):
		self.assertTrue(os.path.isfile(_BUNDLED_WINDROP))


class WindropCommandTest(TestCase):
	def test_passes_paths_as_arguments(self):
		self.assertEqual(
			['windrop.exe', '--keyboard', r'C:\a b.txt', r'C:\c.txt'],
			_windrop_command('windrop.exe', [r'C:\a b.txt', r'C:\c.txt'])
		)


class LocalPathsTest(TestCase):
	def test_archive_entries_are_handed_over_as_local_copies(self):
		copies = {'zip://C:/a.zip/b.pdf': 'file://C:/tmp/fman-open-x/b.pdf'}
		with patch(
				'core.commands.drag_to_app.local_copy',
				side_effect=lambda url, gerund: copies.get(url, url)
		) as local_copy:
			paths = _local_paths(['file://C:/c.txt', 'zip://C:/a.zip/b.pdf'])
		expected = ['C:/c.txt', 'C:/tmp/fman-open-x/b.pdf']
		self.assertEqual(
			[os.path.normpath(p) for p in expected],
			[os.path.normpath(p) for p in paths]
		)
		self.assertEqual('Dragging', local_copy.call_args.args[1])

	def test_none_when_an_entry_cannot_be_copied(self):
		# local_copy has already alerted; the drag must not start with less.
		with patch('core.commands.drag_to_app.local_copy', return_value=None):
			self.assertIsNone(_local_paths(['ftp://host/a.txt']))


@skipUnless(is_windows(), 'Windows-only window enumeration')
class EnumerateWindowsTest(TestCase):
	def test_enumerates_windows_without_win32process(self):
		with patch.dict(sys.modules, {'win32process': None}):
			windows = _enumerate_windows()

		self.assertTrue(windows)
		self.assertTrue(all(isinstance(window, _Window) for window in windows))
		self.assertTrue(any(window.pid > 0 for window in windows))


class PickTargetTest(TestCase):
	def test_returns_first_eligible_window_in_z_order(self):
		windows = [
			_Window(1, 10, 'own', True, False, False, False, False),
			_Window(2, 20, 'first', True, False, False, False, False),
			_Window(3, 30, 'second', True, False, False, False, False),
		]

		self.assertEqual([windows[1], windows[2]], _pick_targets(windows, own_pid=10))

	def test_skips_ineligible_windows(self):
		windows = [
			_Window(1, 10, 'own process', True, False, False, False, False),
			_Window(2, 20, 'invisible', False, False, False, False, False),
			_Window(3, 30, 'minimized', True, True, False, False, False),
			_Window(4, 40, 'tool', True, False, True, False, False),
			_Window(5, 50, 'cloaked', True, False, False, True, False),
			_Window(6, 60, '', True, False, False, False, False),
			_Window(7, 70, 'eligible', True, False, False, False, False),
		]

		self.assertEqual([windows[-1]], _pick_targets(windows, own_pid=10))

	def test_returns_none_when_no_window_qualifies(self):
		windows = [
			_Window(1, 10, 'own process', True, False, False, False, False),
			_Window(2, 20, 'minimized', True, True, False, False, False),
		]

		self.assertEqual([], _pick_targets(windows, own_pid=10))

	def test_prefers_normal_window_over_topmost(self):
		clock = _Window(1, 20, 'clock', True, False, False, False, True)
		thunderbird = _Window(2, 30, 'Thunderbird', True, False, False, False, False)

		self.assertEqual(
			[thunderbird, clock], _pick_targets([clock, thunderbird], own_pid=10)
		)

	def test_falls_back_to_topmost_when_no_normal_window(self):
		clock = _Window(1, 20, 'clock', True, False, False, False, True)

		self.assertEqual([clock], _pick_targets([clock], own_pid=10))

	def test_returns_at_most_five_eligible_windows_in_z_order(self):
		windows = [
			_Window(i, i, 'window %d' % i, True, False, False, False, False)
			for i in range(1, 8)
		]

		self.assertEqual(windows[:5], _pick_targets(windows, own_pid=0))

	def test_puts_topmost_windows_after_normal_windows(self):
		topmost = _Window(1, 1, 'topmost', True, False, False, False, True)
		normal = _Window(2, 2, 'normal', True, False, False, False, False)

		self.assertEqual(
			[normal, topmost], _pick_targets([topmost, normal], own_pid=0)
		)


class ChooseTargetTest(TestCase):
	def test_returns_window_from_quicksearch_result(self):
		window = _Window(1, 42, 'Editor', True, False, False, False, False)

		with patch(
			'core.commands.drag_to_app._get_exe_name', return_value='editor.exe'
		), \
		     patch('core.commands.drag_to_app.show_quicksearch',
		           side_effect=lambda get_items: ('', window)) as quicksearch:
			self.assertIs(window, _choose_target([window], file_count=2))
			items = list(quicksearch.call_args.args[0](''))
			self.assertEqual(1, len(items))
			self.assertIsInstance(items[0], QuicksearchItem)
			self.assertIs(window, items[0].value)
			self.assertEqual('Editor', items[0].title)
			self.assertEqual('editor.exe', items[0].hint)
			self.assertIn('Drag 2 files to the selected app', items[0].description)
			self.assertIn('WASD / arrow keys', items[0].description)

	def test_returns_none_when_quicksearch_is_cancelled(self):
		window = _Window(1, 42, 'Editor', True, False, False, False, False)

		with patch(
			'core.commands.drag_to_app._get_exe_name', return_value='editor.exe'
		), \
		     patch('core.commands.drag_to_app.show_quicksearch', return_value=None):
			self.assertIsNone(_choose_target([window], file_count=1))

	def test_filter_matches_exe_name(self):
		window = _Window(1, 42, 'Visual Studio', True, False, False, False, False)

		def choose(get_items):
			items = list(get_items('CODE'))
			self.assertEqual([window], [item.value for item in items])
			return ('CODE', window)

		with patch(
			'core.commands.drag_to_app._get_exe_name', return_value='Code.exe'
		), \
		     patch('core.commands.drag_to_app.show_quicksearch', side_effect=choose):
			self.assertIs(window, _choose_target([window], file_count=1))


class _CancelPane:
	def get_file_under_cursor(self):
		return 'file://C:/a.txt'
	def get_selected_files(self):
		return []
	@property
	def window(self):
		raise AssertionError('Qt widgets must not be touched off the GUI thread')


class CancelTest(TestCase):
	def test_cancel_touches_no_widget_and_starts_nothing(self):
		# Commands run on a worker thread: raise_()/activateWindow() there froze fman.
		window = _Window(1, 42, 'Editor', True, False, False, False, False)
		module = 'core.commands.drag_to_app.'
		with patch(module + '_find_windrop', return_value='windrop.exe'), \
		     patch(module + '_enumerate_windows', return_value=[window]), \
		     patch(module + '_choose_target', return_value=None), \
		     patch(module + 'local_copy') as local_copy, \
		     patch(module + 'subprocess.Popen') as popen:
			DragToLastUsedApp(_CancelPane())()
		local_copy.assert_not_called()
		popen.assert_not_called()
