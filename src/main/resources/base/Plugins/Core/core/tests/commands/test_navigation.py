from core.commands import navigation
from core.commands.navigation import History
from core.tests.commands import FakePane
from fman import PLATFORM
from fman.url import as_url
from unittest import TestCase, skipUnless
from unittest.mock import patch

class _ArgRecordingPane(FakePane):
	# FakePane keeps command names only; following a shortcut is all about
	# *where* open_directory is sent.
	def run_command(self, name, args=None):
		super().run_command(name, args)
		self.args_run = args

class _PaneWindow:
	def __init__(self, panes):
		self._panes = panes
	def get_panes(self):
		return self._panes

class _NavigationPane(FakePane):
	def __init__(self, panes, url='file:///current'):
		super().__init__(_PaneWindow(panes), url)
		self.path = url
		self.set_path_calls = []
	def get_path(self):
		return self.path
	def set_path(self, path, callback=None):
		self.set_path_calls.append(path)
		if callback:
			callback()
	def move_cursor_home(self):
		pass
	def place_cursor_at(self, url):
		self.cursor_url = url

class GoUpTest(TestCase):
	def test_unix_root_opens_volumes(self):
		pane = self._pane('file:///')
		with patch(
			'core.commands.navigation._get_volumes_url',
			return_value='file:///Volumes'
		):
			navigation.go_up(pane)
		self.assertEqual(['file:///Volumes'], pane.set_path_calls)

	def test_drive_root_opens_volumes_and_highlights_uppercase_drive(self):
		for path in ('file://C:', 'file://C:/', 'file://c:'):
			with self.subTest(path=path):
				pane = self._pane(path)
				with patch(
					'core.commands.navigation._get_volumes_url',
					return_value='drives://'
				):
					navigation.go_up(pane)
				self.assertEqual(['drives://'], pane.set_path_calls)
				self.assertEqual('drives://C:', pane.cursor_url)

	def test_drive_child_keeps_its_existing_parent_and_cursor(self):
		pane = self._pane('file://C:/Users')
		with patch(
			'core.commands.navigation._get_volumes_url',
			return_value='drives://'
		):
			navigation.go_up(pane)
		self.assertEqual(['file://C:'], pane.set_path_calls)
		self.assertEqual('file://C:/Users', pane.cursor_url)

	def test_zip_navigation_keeps_its_existing_parent_and_cursor(self):
		path = 'zip://C:/archive.zip/folder'
		pane = self._pane(path)
		navigation.go_up(pane)
		self.assertEqual(['zip://C:/archive.zip'], pane.set_path_calls)
		self.assertEqual(path, pane.cursor_url)

	def test_unc_share_root_opens_server_with_cursor_on_share(self):
		pane = self._pane('file:////SERVER/share')
		set_path = pane.set_path
		# LocalFileSystem.resolve hands a bare \\server to network://.
		pane.set_path = lambda new_path, callback=None, load_delay_ms=0: set_path(
			new_path.replace('file:////', 'network://'), callback, load_delay_ms
		)
		navigation.go_up(pane)
		self.assertEqual(['network://SERVER'], pane.set_path_calls)
		self.assertEqual('network://SERVER/share', pane.cursor_url)

	def test_first_press_loads_immediately(self):
		pane = self._pane('file://C:/one/two')

		navigation.go_up(pane)

		self.assertEqual([0], pane.load_delays)

	def test_quick_repeat_uses_typing_delay_then_series_expires(self):
		pane = self._pane('file://C:/one/two/three/four')
		self._clock.side_effect = [10, 11, 12.01]

		for _ in range(3):
			navigation.go_up(pane)

		self.assertEqual([0, 275, 0], pane.load_delays)
		self.assertEqual('file://C:/one', pane.path)
		self.assertEqual('file://C:/one/two', pane.cursor_url)

	def test_first_press_can_wait_for_typing_delay(self):
		pane = self._pane('file://C:/one/two')
		self._get_setting.return_value = True

		navigation.go_up(pane)

		self.assertEqual([275], pane.load_delays)

	def test_other_pane_starts_its_own_series(self):
		first = self._pane('file://C:/one/two/three')
		second = self._pane('file://C:/one/two')

		navigation.go_up(first)
		navigation.go_up(second)
		navigation.go_up(first)

		self.assertEqual([0, 275], first.load_delays)
		self.assertEqual([0], second.load_delays)

	def test_zero_typing_delay_disables_wait(self):
		pane = self._pane('file://C:/one/two/three')
		self._get_setting.return_value = True
		self._typing_delay.return_value = 0

		navigation.go_up(pane)
		navigation.go_up(pane)

		self.assertEqual([0, 0], pane.load_delays)

	def setUp(self):
		self._clock = self.enterContext(
			patch.object(navigation, 'monotonic', return_value=10)
		)
		self._get_setting = self.enterContext(
			patch.object(navigation, 'get_setting', return_value=False)
		)
		self._typing_delay = self.enterContext(
			patch.object(navigation, 'typing_delay_ms', return_value=275)
		)

	def _pane(self, path):
		pane = FakePane(url=path)
		pane.path = path
		pane.set_path_calls = []
		pane.load_delays = []
		pane.get_path = lambda: pane.path
		def set_path(new_path, callback=None, load_delay_ms=0):
			pane.set_path_calls.append(new_path)
			pane.load_delays.append(load_delay_ms)
			pane.path = new_path
			if callback:
				callback()
		pane.set_path = set_path
		pane.place_cursor_at = lambda url: setattr(pane, 'cursor_url', url)
		pane.move_cursor_home = lambda: setattr(pane, 'cursor_home', True)
		return pane

@skipUnless(PLATFORM == 'Windows', '.lnk shortcuts are a Windows concept')
class FollowShortcutTest(TestCase):
	def test_visible_only_on_local_shortcuts(self):
		cases = (
			('file://C:/a/x.lnk', True),
			('file://C:/a/x.LNK', True),
			('file://C:/a/x.txt', False),
			('zip://C:/a.zip/x.lnk', False),
			(None, False),
		)
		for url, expected in cases:
			with self.subTest(url=url):
				command = navigation.FollowShortcut(FakePane(url=url))
				self.assertEqual(expected, command.is_visible())
	def test_opens_the_target(self):
		# Any file that certainly exists will do as the target.
		pane = self._follow(target=__file__)
		self.assertEqual(['open_directory'], pane.commands_run)
		self.assertEqual({'url': as_url(__file__)}, pane.args_run)
		self.show_alert.assert_not_called()
	def test_alerts_when_there_is_no_target(self):
		for target in ('', r'C:\does\not\exist\anywhere.exe'):
			with self.subTest(target=target):
				pane = self._follow(target=target)
				self.assertEqual([], pane.commands_run)
				self.show_alert.assert_called_once()
	def _follow(self, target):
		pane = _ArgRecordingPane(url='file://C:/a/x.lnk')
		with patch(
				'core.commands.navigation.shortcut_target', return_value=target
		), patch('core.commands.navigation.show_alert') as self.show_alert:
			navigation.FollowShortcut(pane)()
		return pane

class HistoryTest(TestCase):
	def test_empty_back(self):
		with self.assertRaises(ValueError):
			self._go_back()
	def test_empty_forward(self):
		with self.assertRaises(ValueError):
			self._go_forward()
	def test_single_back(self):
		self._go_to('single item')
		with self.assertRaises(ValueError):
			self._go_back()
	def test_single_forward(self):
		self._go_to('single item')
		with self.assertRaises(ValueError):
			self._go_forward()
	def test_go_back_forward(self):
		self._go_to('a', 'b', 'c')
		self.assertEqual('b', self._go_back())
		self.assertEqual('a', self._go_back())
		self.assertEqual('b', self._go_forward())
		self.assertEqual('c', self._go_forward())
	def test_go_to_after_back(self):
		self._go_to('a', 'b')
		self.assertEqual('a', self._go_back())
		self._go_to('c')
		self.assertEqual(['a', 'c'], self._history._paths)
	def setUp(self):
		super().setUp()
		self._history = History()
	def _go_back(self):
		path = self._history.go_back()
		self._history.path_changed(path)
		return path
	def _go_forward(self):
		path = self._history.go_forward()
		self._history.path_changed(path)
		return path
	def _go_to(self, *paths):
		for path in paths:
			self._history.path_changed(path)

class OnePaneNavigationTest(TestCase):
	def test_open_in_left_or_right_is_hidden_and_noop(self):
		pane = _NavigationPane([])
		pane.window._panes.append(pane)
		for command_type in (navigation.OpenInLeftPane, navigation.OpenInRightPane):
			with self.subTest(command=command_type.__name__):
				command = command_type(pane)
				self.assertFalse(command.is_visible())
				command()
		self.assertEqual([], pane.commands_run)
	def test_show_volumes_out_of_range_uses_current_pane(self):
		pane = _NavigationPane([])
		pane.window._panes.append(pane)
		with patch('core.commands.navigation._get_volumes_url', return_value='drives://'):
			navigation.ShowVolumes(pane)(pane_index=1)
		self.assertEqual(['drives://'], pane.set_path_calls)

class InvertSelectionTest(TestCase):
	def test_default_still_inverts_files_and_folders(self):
		pane = FakePane(url='file:///dir')
		pane.get_path = lambda: 'file:///dir'
		pane.get_selected_files = lambda: ['file:///dir/folder']
		pane.select = lambda urls: setattr(pane, 'selected', list(urls))
		pane.deselect = lambda urls: setattr(pane, 'deselected', list(urls))
		with patch(
			'core.commands.navigation.iterdir', return_value=['folder', 'other.txt']
		):
			navigation.InvertSelection(pane)()
		self.assertEqual(['file:///dir/other.txt'], pane.selected)
		self.assertEqual(['file:///dir/folder'], pane.deselected)

	def test_files_only_keeps_folders_out_of_both_selection_calls(self):
		pane = FakePane(url='file:///dir')
		pane.get_path = lambda: 'file:///dir'
		pane.get_selected_files = lambda: ['file:///dir/selected.txt', 'file:///dir/folder']
		with patch('core.commands.navigation.iterdir', return_value=[
				'selected.txt', 'folder', 'other.txt']), \
				patch(
					'core.commands.navigation.is_dir',
					side_effect=lambda url: url.endswith('/folder'),
				):
			pane.select = lambda urls: setattr(pane, 'selected', list(urls))
			pane.deselect = lambda urls: setattr(pane, 'deselected', list(urls))
			navigation.InvertSelection(pane)(files_only=True)
		self.assertEqual(['file:///dir/other.txt'], pane.selected)
		self.assertEqual(['file:///dir/selected.txt'], pane.deselected)

class SelectAllTest(TestCase):
	def test_files_only_deselects_directories_after_selecting_everything(self):
		pane = FakePane(url='file:///dir')
		pane.get_path = lambda: 'file:///dir'
		pane.select_all = lambda: setattr(pane, 'selected_all', True)
		pane.deselect = lambda urls: setattr(pane, 'deselected', list(urls))
		with patch('core.commands.navigation.iterdir', return_value=[
				'folder', 'file.txt']), \
				patch(
					'core.commands.navigation.is_dir',
					side_effect=lambda url: url.endswith('/folder'),
				):
			navigation.SelectAll(pane)(files_only=True)
		self.assertTrue(pane.selected_all)
		self.assertEqual(['file:///dir/folder'], pane.deselected)
