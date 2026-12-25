"""A shell extension written in Python, called through a real COM vtable."""

from dataclasses import dataclass
from fman.impl.system_context_menu.com import Iid
from fman.impl.system_context_menu.invocation import CommandInfo
from fman.impl.system_context_menu.shell_menu import IID_ICONTEXTMENU2, \
	IID_ICONTEXTMENU3

import ctypes
import win32con
import win32gui

E_FAIL = -2147467259
E_NOINTERFACE = -2147467262
OWNER_DRAWN, IN_SUBMENU, PLAIN = range(3)

@dataclass(frozen=True)
class Invocation:
	owner: int
	verb: int
	directory: str

class FakeExtension:
	"""Adds an owner-drawn entry, a submenu it fills lazily and a plain entry."""
	def __init__(self, versions=(2, 3), error=None):
		self.references = 1
		self.queries = []
		# (method's version, message, wparam, lparam)
		self.messages = []
		# What HandleMenuMsg2 answers per message.
		self.results = {win32con.WM_MEASUREITEM: 1, win32con.WM_DRAWITEM: 1}
		self.message_error = 0
		self.nested_menu = None
		self.invocations = []
		self.invoke_error = 0
		self.on_invoke = lambda: None
		# Called whenever fman calls into the extension.
		self.observe = lambda: None
		self._supported = {
			bytes({2: IID_ICONTEXTMENU2, 3: IID_ICONTEXTMENU3}[version])
			for version in versions
		}
		self._error = error
		pointer, uint = ctypes.c_void_p, ctypes.c_uint
		message = uint, ctypes.c_size_t, ctypes.c_ssize_t
		# Referenced, because the vtable only holds their addresses.
		self._methods = [
			ctypes.WINFUNCTYPE(ctypes.c_long, pointer, *types)(method)
			for method, *types in (
				(self._query_interface, pointer, pointer),
				(self._add_ref,), (self._release,),
				(self._query_context_menu, pointer, uint, uint, uint, uint),
				(self._invoke_command, pointer), (self._unexpected,),
				(self._handle_message, *message),
				(self._handle_message_2, *message, pointer)
			)
		]
		self._vtable = (pointer * len(self._methods))(
			*(ctypes.cast(method, pointer) for method in self._methods)
		)
		self._object = pointer(ctypes.addressof(self._vtable))
		self.pointer = pointer(ctypes.addressof(self._object))

	def _query_interface(self, this, requested, out):
		self.observe()
		requested = bytes(Iid.from_address(requested))
		if requested not in self._supported:
			return E_NOINTERFACE
		self.references += 1
		ctypes.c_void_p.from_address(out).value = this
		return 0

	def _add_ref(self, _):
		self.references += 1
		return self.references

	def _release(self, _):
		self.observe()
		self.references -= 1
		return self.references

	def _query_context_menu(self, _, menu, index, first, last, flags):
		self.observe()
		self.queries.append((index, first, last, flags))
		if self._error is not None:
			return self._error
		self.nested_menu = win32gui.CreatePopupMenu()
		win32gui.AppendMenu(
			self.nested_menu, win32con.MF_GRAYED, 0, 'To be replaced'
		)
		for position, (style, id_, text) in enumerate((
			(win32con.MF_OWNERDRAW, first + OWNER_DRAWN, None),
			(win32con.MF_POPUP, self.nested_menu, '&Nested'),
			(win32con.MF_STRING, first + PLAIN, '&Plain')
		)):
			win32gui.InsertMenu(
				menu, index + position, win32con.MF_BYPOSITION | style, id_, text
			)
		return PLAIN + 1

	def _invoke_command(self, _, info):
		info = CommandInfo.from_address(info)
		# Copied, because the call's data is only valid until it returns.
		self.invocations.append(
			Invocation(info.hwnd, info.lpVerb, info.lpDirectoryW)
		)
		self.on_invoke()
		return self.invoke_error

	def _handle_message(self, _, message, wparam, lparam):
		self._on_message(2, message, wparam, lparam)
		return self.message_error

	def _handle_message_2(self, _, message, wparam, lparam, result):
		self._on_message(3, message, wparam, lparam)
		ctypes.c_ssize_t.from_address(result).value = \
			self.results.get(message, 0)
		return self.message_error

	def _on_message(self, version, message, wparam, lparam):
		self.observe()
		self.messages.append((version, message, wparam, lparam))
		if message == win32con.WM_INITMENUPOPUP and wparam == self.nested_menu:
			win32gui.DeleteMenu(wparam, 0, win32con.MF_BYPOSITION)
			win32gui.AppendMenu(
				wparam, win32con.MF_STRING, self.queries[0][1] + IN_SUBMENU,
				'Inside'
			)

	def _unexpected(self, _):
		return E_FAIL
