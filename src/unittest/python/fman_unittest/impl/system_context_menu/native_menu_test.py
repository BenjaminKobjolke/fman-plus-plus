"""The helper's menu with a fake shell extension, on a hidden desktop."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import ActionSelected, \
	Activity, FailureStage, MenuCancelled, MenuEntry, MenuFailed, MenuRequest, \
	Modifiers, ShellTarget, TargetKind
from unittest import TestCase, skipUnless
from unittest.mock import patch

if is_windows():
	from fman.impl.system_context_menu import native_menu
	from fman.impl.system_context_menu.native_menu import NativeMenu, \
		SHELL_IDS, ShellVerb
	from fman.impl.system_context_menu.shell_menu import ShellMenu
	from fman_unittest.impl.system_context_menu.fake_extension import \
		E_FAIL, FakeExtension, IN_SUBMENU, Invocation, PLAIN
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		get_texts, is_enabled, show_on_hidden_desktop
	from win32con import VK_DOWN, VK_ESCAPE, VK_RETURN, VK_RIGHT, VK_UP
	import win32api
	import win32con
	import win32gui

SEPARATOR = MenuEntry('-', '', None)
ENTRIES = (
	SEPARATOR, MenuEntry('Cu&t', 'ctrl+x', 2), SEPARATOR, SEPARATOR,
	MenuEntry('&Copy', '', 70000), SEPARATOR
)
WINDOWS = 4


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class NativeMenuTest(TestCase):
	def setUp(self):
		self.extension = FakeExtension()
		self.binds = []
		self.activities = []
		# Whoever uses this computer may be typing.
		patcher = patch.object(
			native_menu, 'get_pressed_modifiers', return_value=Modifiers.NONE
		)
		self.get_pressed_modifiers = patcher.start()
		self.addCleanup(patcher.stop)

	def test_shows_entries_in_order_before_the_windows_submenu(self):
		def use(driver):
			root, = driver.wait_for_popups(1)
			self.assertEqual(
				['Cu&t\tCtrl+X', '', '&Copy', '', '&Windows'], get_texts(root)
			)
			driver.press(VK_ESCAPE)
		self.assertEqual(MenuCancelled(), self._show(use))

	def test_selecting_an_fman_entry_returns_its_action(self):
		def use(driver):
			driver.wait_for_popups(1)
			driver.press(VK_DOWN, VK_DOWN, VK_RETURN)
		self.assertEqual(ActionSelected(70000), self._show(use))

	def test_mnemonic_selects_an_fman_entry(self):
		def use(driver):
			driver.wait_for_popups(1)
			driver.type('t')
		self.assertEqual(ActionSelected(2), self._show(use))

	def test_binds_nothing_until_the_submenu_is_expanded(self):
		def use(driver):
			driver.wait_for_popups(1)
			driver.press(VK_UP)
			self.assertEqual([], self.binds)
			driver.press(VK_ESCAPE)
		self._show(use)
		self.assertEqual([], self.binds)
		self.assertEqual(1, self.extension.references)

	def test_expanding_twice_binds_once(self):
		def use(driver):
			driver.wait_for_popups(1)
			driver.press(VK_UP)
			for _ in range(2):
				driver.press(VK_RIGHT)
				_, submenu = driver.wait_for_popups(2)
				self.assertEqual(['', '&Nested', '&Plain'], get_texts(submenu))
				driver.press(VK_ESCAPE)
				driver.wait_for_popups(1)
			driver.press(VK_ESCAPE)
		self.assertEqual(MenuCancelled(), self._show(use))
		(request, owner), = self.binds
		self.assertIs(self.request, request)
		self.assertEqual(self.owner, owner)
		self.assertEqual(1, len(self.extension.queries))
		self.assertEqual(0, self.extension.references)

	def test_keys_held_while_choosing_belong_to_the_shell_entry(self):
		def use(driver):
			self._expand(driver)
			driver.press(VK_RETURN)
		self.get_pressed_modifiers.return_value = Modifiers.SHIFT
		self.assertEqual(Modifiers.SHIFT, self._show(use).modifiers)

	def test_shell_entry_returns_its_offset(self):
		def use(driver):
			submenu = self._expand(driver)
			driver.move_to(submenu, 2)
			driver.press(VK_RETURN)
		self.assertEqual(ShellVerb(PLAIN), self._show(use))
		self.assertEqual(0, self.extension.references)

	def test_nested_menu_is_filled_by_its_extension(self):
		def use(driver):
			submenu = self._expand(driver)
			driver.move_to(submenu, 1)
			driver.press(VK_RIGHT)
			nested = driver.wait_for_popups(3)[-1]
			self.assertEqual(['Inside'], get_texts(nested))
			driver.press(VK_RETURN)
		self.assertEqual(ShellVerb(IN_SUBMENU), self._show(use))

	def test_extension_measures_and_draws_its_entries(self):
		def use(driver):
			self._expand(driver)
			driver.wait_until(lambda: self._messages(win32con.WM_DRAWITEM))
			driver.press(VK_ESCAPE, VK_ESCAPE)
		self._show(use)
		self.assertTrue(self._messages(win32con.WM_MEASUREITEM))

	def test_extension_answers_unknown_characters_in_its_menus_only(self):
		self.extension.results[win32con.WM_MENUCHAR] = \
			win32api.MAKELONG(2, win32con.MNC_EXECUTE)
		def use(driver):
			self._expand(driver)
			driver.press(VK_ESCAPE)
			driver.wait_for_popups(1)
			driver.type('ü')
			driver.press(VK_RIGHT)
			driver.wait_for_popups(2)
			self.assertEqual([], self._messages(win32con.WM_MENUCHAR))
			driver.type('ü')
		self.assertEqual(ShellVerb(PLAIN), self._show(use))

	def test_failing_shell_keeps_the_other_entries_usable(self):
		self.extension = FakeExtension(error=E_FAIL)
		def use(driver):
			submenu = self._expand(driver)
			self.assertEqual(
				['Windows cannot show its menu for this selection'],
				get_texts(submenu)
			)
			self.assertFalse(is_enabled(submenu, 0))
			driver.press(VK_ESCAPE)
			driver.wait_for_popups(1)
			driver.press(VK_DOWN, VK_RETURN)
		self.assertEqual(ActionSelected(2), self._show(use))
		self.assertEqual(0, self.extension.references)

	def test_click_outside_cancels(self):
		def use(driver):
			_, window = driver.wait_for_popups(1) and driver.popups()[0]
			_, _, right, bottom = win32gui.GetWindowRect(window)
			driver.click(right + 50, bottom + 50)
		self.assertEqual(MenuCancelled(), self._show(use))

	def test_menu_opens_at_the_position(self):
		def use(driver):
			driver.wait_for_popups(1)
			(_, window), = driver.popups()
			self.assertEqual(
				(200, 150), win32gui.GetWindowRect(window)[:2]
			)
			driver.press(VK_ESCAPE)
		self._show(use)

	def test_negative_position_reaches_windows_unchanged(self):
		with patch.object(
			native_menu.win32gui, 'TrackPopupMenu', return_value=0
		) as track:
			result = self._show(lambda _: None, position=(-1900, -20))
		self.assertEqual((-1900, -20), track.call_args.args[2:4])
		self.assertEqual(MenuFailed(FailureStage.MENU), result)

	def test_menu_without_the_foreground_is_not_shown(self):
		with patch.object(
			native_menu.win32gui, 'GetForegroundWindow', return_value=1
		):
			self.assertEqual(
				MenuFailed(FailureStage.MENU), self._show(lambda _: None)
			)

	def test_reports_every_call_into_an_extension(self):
		observed = []
		self.extension.observe = lambda: observed.append(self.activities[-1])
		def use(driver):
			submenu = self._expand(driver)
			driver.move_to(submenu, 1)
			driver.press(VK_RIGHT)
			driver.wait_for_popups(3)
			self.assertEqual(Activity.IDLE, self.activities[-1])
			driver.press(VK_ESCAPE, VK_ESCAPE, VK_ESCAPE)
		self._show(use)
		self.assertTrue(self._messages(win32con.WM_INITMENUPOPUP))
		self.assertEqual({Activity.BUSY}, set(observed))
		self.assertEqual(Activity.IDLE, self.activities[-1])

	def test_waits_for_the_user_once_the_menu_is_open(self):
		def use(driver):
			driver.wait_for_popups(1)
			self.assertEqual([Activity.IDLE], self.activities)
			driver.press(VK_ESCAPE)
		self._show(use)

	def test_binding_and_filling_are_separate_calls(self):
		def bind(request, owner):
			self.assertEqual(Activity.BUSY, self.activities[-1])
			self.activities.append('bind')
			return self._bind(request, owner)
		def use(driver):
			self._expand(driver)
			driver.press(VK_ESCAPE, VK_ESCAPE)
		self._show(use, bind=bind)
		self.assertEqual(
			['bind', Activity.IDLE, Activity.BUSY, Activity.IDLE],
			self.activities[2:6]
		)

	def test_a_call_inside_another_call_does_not_end_it(self):
		# Extensions may handle window messages while they fill the menu.
		def bind(request, owner):
			win32gui.SendMessage(
				owner, win32con.WM_INITMENUPOPUP, win32gui.CreatePopupMenu(), 0
			)
			self.assertEqual(Activity.BUSY, self.activities[-1])
			return self._bind(request, owner)
		def use(driver):
			self._expand(driver)
			driver.press(VK_ESCAPE, VK_ESCAPE)
		self.assertEqual(MenuCancelled(), self._show(use, bind=bind))

	def test_invokes_with_the_living_owner_and_extension(self):
		def use(driver):
			submenu = self._expand(driver)
			driver.move_to(submenu, 2)
			driver.press(VK_RETURN)
		states = []
		self.extension.on_invoke = lambda: states.append((
			win32gui.IsWindow(self.owner), self.extension.references
		))
		self._show(use, after=lambda menu, verb: menu.invoke(verb))
		self.assertEqual(
			[Invocation(self.owner, PLAIN, 'C:\\')], self.extension.invocations
		)
		(is_window, references), = states
		self.assertTrue(is_window)
		self.assertGreater(references, 0)
		self.assertEqual(0, self.extension.references)

	def test_close_request_cancels_the_menu(self):
		def use(driver):
			self._expand(driver)
			win32gui.PostMessage(driver.owner(), win32con.WM_CLOSE, 0, 0)
		is_closing = []
		result = self._show(
			use, after=lambda menu, _: is_closing.append(menu.is_closing)
		)
		self.assertEqual(MenuCancelled(), result)
		self.assertEqual([True], is_closing)

	def test_owner_window_is_destroyed(self):
		for _ in range(2):
			self._show(lambda driver: (
				driver.wait_for_popups(1), driver.press(VK_ESCAPE)
			))
			self.assertFalse(win32gui.IsWindow(self.owner))

	def test_ids_of_shell_and_fman_do_not_overlap(self):
		self.assertNotIn(0, SHELL_IDS)
		self.assertLess(SHELL_IDS[-1], native_menu.FIRST_FMAN_ID)

	def _show(
		self, use, position=(200, 150), bind=None, after=lambda *_: None
	):
		self.request = MenuRequest(
			ShellTarget(TargetKind.ITEMS, ('C:\\a.txt',)), ENTRIES, position,
			Modifiers.NONE
		)
		def show():
			with NativeMenu(
				self.request, self.activities.append, bind or self._bind
			) as menu:
				self.owner = menu.owner
				result = menu.track()
				after(menu, result)
				return result
		return show_on_hidden_desktop(show, use)

	def _bind(self, request, owner):
		self.binds.append((request, owner))
		return ShellMenu(self.extension.pointer, 0)

	def _expand(self, driver):
		driver.wait_for_popups(1)
		driver.press(VK_UP, VK_RIGHT)
		return driver.wait_for_popups(2)[-1]

	def _messages(self, message):
		return [m for m in self.extension.messages if m[1] == message]
