"""fman's own submenus in the helper's menu, on a hidden desktop."""

from fbs_runtime.platform import is_windows
from fman.impl.context_menu_entries import Submenu
from fman.impl.system_context_menu.models import ActionSelected, \
	MenuCancelled, MenuEntry, MenuRequest, Modifiers, ShellTarget, TargetKind
from fman_unittest.impl.system_context_menu.native_menu_case import \
	NativeMenuCase
from unittest import skipUnless
from unittest.mock import patch

import ctypes

if is_windows():
	from fman.impl.system_context_menu.native_menu import NativeMenu
	from fman_unittest.impl.system_context_menu.hidden_desktop import get_texts
	from win32con import VK_DOWN, VK_ESCAPE, VK_RETURN, VK_RIGHT
	import win32con
	import win32gui


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class NativeSubmenusTest(NativeMenuCase):
	def test_fman_submenu_leaf_returns_its_action_and_releases_popups(self):
		handles = []
		def use(driver):
			handles.extend(driver.wait_for_popups(1))
			driver.press(VK_DOWN, VK_RIGHT)
			_, colours = driver.wait_for_popups(2)
			handles.append(colours)
			self.assertEqual(['More'], get_texts(colours))
			driver.press(VK_RIGHT)
			_, _, more = driver.wait_for_popups(3)
			handles.append(more)
			self.assertEqual(['Green\tAlt+G'], get_texts(more))
			driver.press(VK_RETURN)
		self.assertEqual(
			ActionSelected(2), self._show(use, entries=self._colour_entries())
		)
		for handle in handles:
			self.assertFalse(ctypes.windll.user32.IsMenu(ctypes.c_void_p(handle)))

	def test_fman_submenu_messages_stay_out_of_loaded_shell_extension(self):
		def use(driver):
			self._expand(driver)
			driver.press(VK_ESCAPE)
			driver.wait_for_popups(1)
			shell_messages = list(self.extension.messages)
			driver.press(VK_DOWN, VK_RIGHT)
			driver.wait_for_popups(2)
			driver.press(VK_RIGHT)
			driver.wait_for_popups(3)
			driver.type('ü')
			driver.press(VK_ESCAPE, VK_ESCAPE, VK_ESCAPE)
			self.assertEqual(shell_messages, self.extension.messages)
		self.assertEqual(
			MenuCancelled(), self._show(use, entries=self._colour_entries())
		)

	def test_failed_popup_attachment_releases_all_popups_and_owner(self):
		handles = []
		create = win32gui.CreatePopupMenu
		append = win32gui.AppendMenu
		def create_popup():
			menu = create()
			handles.append(menu)
			return menu
		def append_entry(menu, flags, item, caption):
			if flags == win32con.MF_POPUP and caption == 'More':
				raise win32gui.error('Cannot attach the popup')
			return append(menu, flags, item, caption)
		request = MenuRequest(
			ShellTarget(TargetKind.ITEMS, ('C:\\a.txt',)),
			self._colour_entries(), (200, 150), Modifiers.NONE
		)
		menu = NativeMenu(request, self.activities.append, self._bind)
		with patch.object(win32gui, 'CreatePopupMenu', side_effect=create_popup), \
				patch.object(win32gui, 'AppendMenu', side_effect=append_entry):
			with self.assertRaises(win32gui.error), menu:
				self.fail('Menu setup should have raised')
		self.assertGreaterEqual(len(handles), 3)
		for handle in handles:
			self.assertFalse(ctypes.windll.user32.IsMenu(ctypes.c_void_p(handle)))
		self.assertFalse(win32gui.IsWindow(menu.owner))

	def _colour_entries(self):
		return (Submenu('Colour', (
			Submenu('More', (MenuEntry('Green', 'Alt+G', 2),)),
		)),)
