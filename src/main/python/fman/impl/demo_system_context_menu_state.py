"""How to ask Windows about an open native menu.

Must not import win32ui: that hooks the importing thread, which can then no
longer change to another desktop, as the tests do.
"""

import win32con
import win32gui

MENU_CLASS = '#32768'
MN_GETHMENU = 0x01E1

def get_entry_state(menu: int, position: int) -> int:
	# The high byte is the number of entries when the entry is a submenu.
	return win32gui.GetMenuState(menu, position, win32con.MF_BYPOSITION) & 0xFF
