"""The context menu that Windows and its extensions offer for a target."""

from fman.impl.system_context_menu.com import call, com_method, parse_iid, \
	query_interface, release
from fman.impl.system_context_menu.invocation import CommandInfo
from fman.impl.system_context_menu.models import MenuRequest, Modifiers, \
	ShellTarget, TargetKind
from typing import Any, Optional, Sequence, Tuple

import ctypes
import ntpath
import win32con

IID_ICONTEXTMENU2 = parse_iid('000214f4-0000-0000-c000-000000000046')
IID_ICONTEXTMENU3 = parse_iid('bcfce0a0-ec17-11d0-8d10-00a0c90f2719')
_IID_ICONTEXTMENU = parse_iid('000214e4-0000-0000-c000-000000000046')
_IID_ISHELLFOLDER = parse_iid('000214e6-0000-0000-c000-000000000046')

_CMF_ITEMMENU = 0x80
_CMF_EXTENDEDVERBS = 0x100
# Otherwise some submenus are filled after they were shown.
_CMF_SYNCCASCADEMENU = 0x1000

class ShellMenu:
	"""Owns the given reference to an IContextMenu until release()."""
	def __init__(
		self, context_menu: ctypes.c_void_p, query_flags: int
	) -> None:
		self._menu = context_menu
		self._query_flags = query_flags
		self._menu3 = query_interface(context_menu, IID_ICONTEXTMENU3)
		self._menu2 = None if self._menu3 \
			else query_interface(context_menu, IID_ICONTEXTMENU2)
	def populate(self, menu: int, ids: range) -> None:
		"""Insert the entries at the top. An entry's offset is its verb."""
		call(
			_query_context_menu, self._menu, menu, 0, ids[0], ids[-1],
			self._query_flags
		)
	def handle_message(
		self, message: int, wparam: int, lparam: int
	) -> Optional[int]:
		"""What to answer Windows. None means that no extension handled it."""
		try:
			if self._menu3:
				result = ctypes.c_ssize_t()
				call(
					_handle_menu_msg_2, self._menu3, message, wparam, lparam,
					ctypes.byref(result)
				)
				return result.value
			if self._menu2 and message != win32con.WM_MENUCHAR:
				call(_handle_menu_msg, self._menu2, message, wparam, lparam)
				return int(message != win32con.WM_INITMENUPOPUP)
		except OSError:
			pass
		return None
	def invoke(self, info: CommandInfo) -> None:
		"""Raises OSError when the action failed or the user canceled it."""
		call(_invoke_command, self._menu, ctypes.byref(info))
	def release(self) -> None:
		for reference in (self._menu3, self._menu2, self._menu):
			if reference:
				release(reference)

def bind_shell_menu(request: MenuRequest, owner: int) -> ShellMenu:
	"""Loads the extensions. Raises OSError when a target does not exist."""
	return ShellMenu(
		_get_context_menu(request.target, owner), get_query_flags(request)
	)

def get_query_flags(request: MenuRequest) -> int:
	flags = _CMF_SYNCCASCADEMENU
	if request.target.kind == TargetKind.ITEMS:
		flags |= _CMF_ITEMMENU
	if Modifiers.SHIFT in request.modifiers:
		flags |= _CMF_EXTENDEDVERBS
	return flags

class ItemIds:
	"""Shell item ID lists, which are freed at the end of the with block."""
	def __init__(self) -> None:
		self._pointers = []
	def __enter__(self) -> 'ItemIds':
		return self
	def __exit__(self, *_: Any) -> None:
		for pointer in self._pointers:
			_shell32.ILFree(pointer)
	def parse(self, path: str) -> ctypes.c_void_p:
		result = self._add()
		call(
			_shell32.SHParseDisplayName, path, None, ctypes.byref(result), 0,
			None
		)
		return result
	def parse_child(
		self, folder: ctypes.c_void_p, name: str
	) -> ctypes.c_void_p:
		result = self._add()
		call(
			_parse_display_name, folder, None, None, name, None,
			ctypes.byref(result), None
		)
		return result
	def _add(self) -> ctypes.c_void_p:
		self._pointers.append(ctypes.c_void_p())
		return self._pointers[-1]

def bind_items(
	paths: Sequence[str], ids: ItemIds
) -> Tuple[ctypes.c_void_p, Sequence[ctypes.c_void_p]]:
	"""The items' folder, which the caller releases, and their IDs in it."""
	directory, name = ntpath.split(paths[0])
	if name:
		# Not SHParseDisplayName(...) for each item. It moves some, such as
		# the user's Desktop, to a parent that the other items do not have.
		folder = _bind_folder(directory, ids)
		try:
			return folder, [
				ids.parse_child(folder, ntpath.basename(path)) for path in paths
			]
		except OSError:
			release(folder)
			raise
	# Drives and network shares.
	folder = ctypes.c_void_p()
	items = [ids.parse(path) for path in paths]
	call(
		_shell32.SHBindToParent, items[0], ctypes.byref(_IID_ISHELLFOLDER),
		ctypes.byref(folder), None
	)
	return folder, [
		ctypes.c_void_p(_shell32.ILFindLastID(item)) for item in items
	]

def _bind_folder(path: str, ids: ItemIds) -> ctypes.c_void_p:
	folder = ctypes.c_void_p()
	call(
		_shell32.SHBindToObject, None, ids.parse(path), None,
		ctypes.byref(_IID_ISHELLFOLDER), ctypes.byref(folder)
	)
	return folder

def _get_context_menu(target: ShellTarget, owner: int) -> ctypes.c_void_p:
	result = ctypes.c_void_p()
	with ItemIds() as ids:
		if target.kind == TargetKind.BACKGROUND:
			folder, children = _bind_folder(target.paths[0], ids), None
		else:
			folder, children = bind_items(target.paths, ids)
		try:
			if children is None:
				call(
					_create_view_object, folder, owner,
					ctypes.byref(_IID_ICONTEXTMENU), ctypes.byref(result)
				)
			else:
				call(
					_get_ui_object_of, folder, owner, len(children),
					(ctypes.c_void_p * len(children))(*children),
					ctypes.byref(_IID_ICONTEXTMENU), None, ctypes.byref(result)
				)
		finally:
			release(folder)
	return result

def _declare(name, restype, *argtypes):
	function = getattr(_shell32, name)
	function.restype, function.argtypes = restype, argtypes

_POINTER, _UINT = ctypes.c_void_p, ctypes.c_uint
_MESSAGE = _UINT, ctypes.c_size_t, ctypes.c_ssize_t
_parse_display_name = com_method(
	3, _POINTER, _POINTER, ctypes.c_wchar_p, _POINTER, _POINTER, _POINTER
)
_create_view_object = com_method(8, _POINTER, _POINTER, _POINTER)
_get_ui_object_of = com_method(
	10, _POINTER, _UINT, _POINTER, _POINTER, _POINTER, _POINTER
)
_query_context_menu = com_method(3, _POINTER, _UINT, _UINT, _UINT, _UINT)
_invoke_command = com_method(4, _POINTER)
_handle_menu_msg = com_method(6, *_MESSAGE)
_handle_menu_msg_2 = com_method(7, *_MESSAGE, _POINTER)
_shell32 = ctypes.windll.shell32
_declare(
	'SHParseDisplayName', ctypes.HRESULT, ctypes.c_wchar_p, _POINTER, _POINTER,
	ctypes.c_ulong, _POINTER
)
_declare(
	'SHBindToObject', ctypes.HRESULT, _POINTER, _POINTER, _POINTER, _POINTER,
	_POINTER
)
_declare(
	'SHBindToParent', ctypes.HRESULT, _POINTER, _POINTER, _POINTER, _POINTER
)
_declare('ILFindLastID', _POINTER, _POINTER)
_declare('ILFree', None, _POINTER)
