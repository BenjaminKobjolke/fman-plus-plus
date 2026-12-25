"""The native menus of all programs, as Windows reports them.

Import this only on Windows, and only when a demo needs it.
"""

from fman.impl.demo_system_context_menu_capture import WindowImage
from fman.impl.demo_system_context_menu_windows import MenuItem, MenuKey, \
	MenuOwner, MenuPopup, RecordedMenus
from fman.impl.demo_window import current_process_tree
from fman.impl.scripting.window_paint import print_window_image
from fman.impl.system_context_menu.native_menu import OWNER_CLASS
from PyQt5.QtCore import QPoint, QRect
from typing import List, Optional, Sequence, Set, Tuple

import ctypes
import os
import win32api
import win32con
import win32gui
import win32process
import win32ui

MENU_CLASS = '#32768'
MN_GETHMENU = 0x01E1

_PER_MONITOR_AWARE_V2 = -4
# Short, because fman's own window waits meanwhile. The caller asks again.
_REPLY_TIMEOUT_MS = 100
_KEYS = {
	MenuKey.DOWN: win32con.VK_DOWN, MenuKey.RIGHT: win32con.VK_RIGHT,
	MenuKey.ESCAPE: win32con.VK_ESCAPE
}

class Win32MenuWindows:
	"""Implements MenuWindows."""
	def owners(self) -> Sequence[MenuOwner]:
		windows: List[int] = []
		try:
			win32gui.EnumWindows(
				lambda window, _: windows.append(window), None
			)
		except win32gui.error:
			# The desktop has no windows, like a new hidden one.
			return []
		return [owner for owner in map(self.identify, windows) if owner]
	def identify(self, window: int) -> Optional[MenuOwner]:
		if _get_class(window) != OWNER_CLASS:
			return None
		thread_id, process_id = _get_thread(window)
		return MenuOwner(process_id, thread_id, window) if thread_id else None
	def process_ids(self, root_pid: int) -> Set[int]:
		return current_process_tree(root_pid)
	def popups(self, thread_id: int) -> Optional[Sequence[MenuPopup]]:
		windows: List[int] = []
		try:
			win32gui.EnumThreadWindows(
				thread_id, lambda window, _: windows.append(window), None
			)
		except win32gui.error:
			# The thread ended or has no windows any more.
			return []
		result = []
		for window in windows:
			if _get_class(window) != MENU_CLASS \
				or not win32gui.IsWindowVisible(window):
				continue
			try:
				_, menu = win32gui.SendMessageTimeout(
					window, MN_GETHMENU, 0, 0, win32con.SMTO_ABORTIFHUNG,
					_REPLY_TIMEOUT_MS
				)
			except win32gui.error:
				if win32gui.IsWindow(window):
					return None
				continue
			owner_thread, process_id = _get_thread(window)
			if menu:
				result.append(MenuPopup(
					_normalize(menu), window, process_id, owner_thread
				))
		return result
	def items(self, menu: int) -> Sequence[MenuItem]:
		try:
			return [
				_get_item(menu, i)
				for i in range(win32gui.GetMenuItemCount(menu))
			]
		except win32gui.error:
			# The menu was closed.
			return []
	def press(self, thread_id: int, key: MenuKey) -> None:
		win32api.PostThreadMessage(
			thread_id, win32con.WM_KEYDOWN, _KEYS[key], 0
		)

class Win32MenuDesktop:
	"""Implements MenuDesktop."""
	def watch_menus(self) -> RecordedMenus:
		return RecordedMenus(Win32MenuWindows(), os.getpid())
	def read_image(self, window: int) -> Optional[WindowImage]:
		return read_window_image(window)
	def foreground_window(self) -> int:
		return win32gui.GetForegroundWindow()
	def press_down(self) -> None:
		# Extended, or else it is the 2 of the number pad.
		flags = win32con.KEYEVENTF_EXTENDEDKEY
		win32api.keybd_event(win32con.VK_DOWN, 0, flags, 0)
		win32api.keybd_event(
			win32con.VK_DOWN, 0, flags | win32con.KEYEVENTF_KEYUP, 0
		)

def read_window_image(window: int) -> Optional[WindowImage]:
	"""None when Windows does not draw it. Call it in a thread of its own."""
	# As in the helper. Otherwise, Windows converts the position and the size.
	_user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
	try:
		left, top, _, _ = win32gui.GetWindowRect(window)
		image = print_window_image(window)
	except (win32gui.error, win32ui.error):
		# It was closed in the meantime, or Windows is short of memory.
		return None
	if image is None:
		return None
	return WindowImage(QRect(QPoint(left, top), image.size()), image)

def get_entry_state(menu: int, position: int) -> int:
	# The high byte is the number of entries when the entry is a submenu.
	return win32gui.GetMenuState(menu, position, win32con.MF_BYPOSITION) & 0xFF

def _get_item(menu: int, position: int) -> MenuItem:
	state = win32gui.GetMenuState(menu, position, win32con.MF_BYPOSITION)
	submenu = _normalize(win32gui.GetSubMenu(menu, position))
	return MenuItem(
		submenu=submenu,
		is_enabled=not state & (win32con.MF_GRAYED | win32con.MF_DISABLED),
		# See get_entry_state(...) for why not for a submenu.
		is_separator=not submenu and bool(state & win32con.MF_SEPARATOR),
		is_highlighted=bool(state & win32con.MF_HILITE)
	)

def _get_class(window: int) -> Optional[str]:
	try:
		return win32gui.GetClassName(window)
	except win32gui.error:
		# It was closed in the meantime.
		return None

def _get_thread(window: int) -> Tuple[int, int]:
	"""The thread and the process, both 0 when the window was closed."""
	try:
		return win32process.GetWindowThreadProcessId(window)
	except win32process.error:
		return 0, 0

def _normalize(menu: int) -> int:
	# Only these bits count, and the others depend on who passed the handle.
	return menu & 0xFFFFFFFF

# Not windll.user32, which shares its argtypes with all other modules.
_user32 = ctypes.WinDLL('user32')
_user32.SetThreadDpiAwarenessContext.argtypes = ctypes.c_void_p,
_user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
