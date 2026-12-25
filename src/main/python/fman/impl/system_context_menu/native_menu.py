"""Show fman's entries and a Windows submenu in one native popup menu."""

from contextlib import contextmanager
from dataclasses import dataclass
from fman.impl.system_context_menu.invocation import create_command_info, \
	get_pressed_modifiers
from fman.impl.system_context_menu.models import ActionSelected, \
	Activity, FailureStage, MenuCancelled, MenuEntry, MenuFailed, \
	MenuRequest, Modifiers, SEPARATOR_CAPTION
from fman.impl.system_context_menu.shell_menu import ShellMenu, \
	bind_shell_menu
from PyQt5.QtGui import QKeySequence
from types import TracebackType
from typing import Callable, Iterator, Optional, Type, Union

import ctypes
import os
import win32con
import win32gui
import win32process

# Extensions may expect IDs in the range that Explorer uses. 0 is "cancelled".
SHELL_IDS = range(1, 0x8000)
FIRST_FMAN_ID = SHELL_IDS.stop

_WINDOWS_CAPTION = '&Windows'
_LOADING_CAPTION = 'Loading...'
_UNAVAILABLE_CAPTION = 'Windows cannot show its menu for this selection'

_WINDOW_CLASS = 'fmanContextMenuOwner'

@dataclass(frozen=True)
class ShellVerb:
	"""An entry of the Windows submenu, as its extensions number them."""
	offset: int
	# Not those that opened the menu: Shift + right-click shows more entries,
	# but Shift while choosing Delete skips the recycle bin.
	modifiers: Modifiers = Modifiers.NONE

MenuChoice = Union[MenuCancelled, ActionSelected, ShellVerb, MenuFailed]

class NativeMenu:
	"""Use as a context manager, on a thread that initialized OLE."""
	def __init__(
		self, request: MenuRequest,
		report_activity: Callable[[Activity], None],
		bind: Callable[[MenuRequest, int], ShellMenu] = bind_shell_menu
	) -> None:
		self._request = request
		self._report_activity = report_activity
		self._bind = bind
		self._shell_menu: Optional[ShellMenu] = None
		self._was_expanded = False
		self._was_shown = False
		self._is_calling_shell = False
		self._previous_window = 0
		# Whether fman asked this process to exit.
		self.is_closing = False
	def __enter__(self) -> 'NativeMenu':
		window_class = win32gui.WNDCLASS()
		window_class.lpszClassName = _WINDOW_CLASS
		window_class.lpfnWndProc = self._on_message
		win32gui.RegisterClass(window_class)
		# At the position, because its monitor determines the menu's scaling.
		self.owner = win32gui.CreateWindowEx(
			win32con.WS_EX_TOOLWINDOW, _WINDOW_CLASS, '', win32con.WS_POPUP,
			*self._request.position, 0, 0, 0, 0, 0, None
		)
		self._submenu = win32gui.CreatePopupMenu()
		self._show_note(_LOADING_CAPTION)
		self._menu = win32gui.CreatePopupMenu()
		self._add_entries()
		return self
	def __exit__(
		self, exc_type: Optional[Type[BaseException]],
		exc: Optional[BaseException], traceback: Optional[TracebackType]
	) -> None:
		# Also destroys the submenu and the extensions' menus in it.
		win32gui.DestroyMenu(self._menu)
		self._release_shell_menu()
		win32gui.DestroyWindow(self.owner)
		win32gui.UnregisterClass(_WINDOW_CLASS, None)
	def track(self) -> MenuChoice:
		"""Show the menu until the user chose an entry or closed it."""
		if not self._take_foreground():
			return MenuFailed(FailureStage.MENU)
		id_ = win32gui.TrackPopupMenu(
			self._menu, win32con.TPM_RETURNCMD | win32con.TPM_RIGHTBUTTON,
			*self._request.position, 0, self.owner, None
		)
		if not self._was_shown:
			return MenuFailed(FailureStage.MENU)
		if id_ in SHELL_IDS:
			return ShellVerb(
				id_ - SHELL_IDS.start, get_pressed_modifiers()
			)
		if id_ in self._action_ids:
			return ActionSelected(self._action_ids[id_])
		return MenuCancelled()
	def invoke(self, verb: ShellVerb) -> None:
		"""Raises OSError when the action failed or the user canceled it."""
		self._shell_menu.invoke(
			create_command_info(
				self._request, verb.offset, self.owner, verb.modifiers
			)
		)
	def return_foreground(self) -> None:
		"""Otherwise, keys would go to an invisible window.

		Not only to the owner: closed dialogs can leave one of Windows behind.
		"""
		if self._previous_window not in (0, self.owner) \
			and belongs_to_us(win32gui.GetForegroundWindow()):
			try:
				win32gui.SetForegroundWindow(self._previous_window)
			except win32gui.error:
				# It was closed in the meantime.
				pass
	def _add_entries(self) -> None:
		self._action_ids = {}
		needs_separator = False
		for id_, entry in enumerate(self._request.entries, FIRST_FMAN_ID):
			if entry.caption == SEPARATOR_CAPTION:
				# Like fman's ordinary menu, show no leading or double ones.
				needs_separator = bool(self._action_ids)
				continue
			if needs_separator:
				self._append(win32con.MF_SEPARATOR, 0, '')
				needs_separator = False
			self._append(win32con.MF_STRING, id_, _get_label(entry))
			self._action_ids[id_] = entry.action_id
		if self._action_ids:
			self._append(win32con.MF_SEPARATOR, 0, '')
		self._append(win32con.MF_POPUP, self._submenu, _WINDOWS_CAPTION)
	def _append(self, flags: int, id_: int, text: str) -> None:
		win32gui.AppendMenu(self._menu, flags, id_, text)
	def _take_foreground(self) -> bool:
		"""Without it, neither keys nor clicks elsewhere reach the menu."""
		self._previous_window = win32gui.GetForegroundWindow()
		try:
			win32gui.SetForegroundWindow(self.owner)
		except win32gui.error:
			# 0 means that no other window has it either.
			return win32gui.GetForegroundWindow() in (0, self.owner)
		return True
	def _on_message(
		self, window: int, message: int, wparam: int, lparam: int
	) -> int:
		if message == win32con.WM_CLOSE:
			# Not the default, which destroys the window while it is in use.
			self.is_closing = True
			ctypes.windll.user32.EndMenu()
			return 0
		if message == win32con.WM_INITMENUPOPUP:
			if not self._was_shown:
				self._was_shown = True
				self._report_activity(Activity.IDLE)
			if _is_same(wparam, self._submenu) and not self._was_expanded:
				self._was_expanded = True
				self._expand()
		if self._shell_menu and self._concerns_shell(message, wparam, lparam):
			with self._calling_shell():
				result = self._shell_menu.handle_message(
					message, wparam, lparam
				)
			if result is not None:
				return result
		return win32gui.DefWindowProc(window, message, wparam, lparam)
	def _concerns_shell(self, message: int, wparam: int, lparam: int) -> bool:
		if message == win32con.WM_INITMENUPOPUP:
			return not _is_same(wparam, self._menu)
		if message == win32con.WM_MENUCHAR:
			return not _is_same(lparam, self._menu)
		# Only extensions draw their entries themselves.
		return message in (win32con.WM_MEASUREITEM, win32con.WM_DRAWITEM)
	def _expand(self) -> None:
		_clear(self._submenu)
		try:
			with self._calling_shell():
				self._shell_menu = self._bind(self._request, self.owner)
			with self._calling_shell():
				self._shell_menu.populate(self._submenu, SHELL_IDS)
		except OSError:
			_clear(self._submenu)
			self._release_shell_menu()
		if not win32gui.GetMenuItemCount(self._submenu):
			self._show_note(_UNAVAILABLE_CAPTION)
	def _show_note(self, text: str) -> None:
		win32gui.AppendMenu(self._submenu, win32con.MF_GRAYED, 0, text)
	def _release_shell_menu(self) -> None:
		shell_menu, self._shell_menu = self._shell_menu, None
		if shell_menu:
			with self._calling_shell():
				shell_menu.release()
	@contextmanager
	def _calling_shell(self) -> Iterator[None]:
		"""Lets fman notice when an extension does not return."""
		if self._is_calling_shell:
			# An extension handles window messages during another call.
			yield
			return
		self._is_calling_shell = True
		self._report_activity(Activity.BUSY)
		try:
			yield
		finally:
			self._is_calling_shell = False
			self._report_activity(Activity.IDLE)

def belongs_to_us(window: Optional[int]) -> bool:
	if not window:
		return False
	_, process_id = win32process.GetWindowThreadProcessId(window)
	return process_id == os.getpid()

def _get_label(entry: MenuEntry) -> str:
	# Through Qt, to spell the keys like fman's ordinary menu.
	shortcut = QKeySequence(entry.shortcut).toString(QKeySequence.NativeText)
	return entry.caption + ('\t' + shortcut if shortcut else '')

def _clear(menu: int) -> None:
	while win32gui.GetMenuItemCount(menu):
		win32gui.DeleteMenu(menu, 0, win32con.MF_BYPOSITION)

def _is_same(handle: int, other: int) -> bool:
	# Only these bits count, and the others depend on who passed the handle.
	return (handle ^ other) & 0xFFFFFFFF == 0
