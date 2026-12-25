"""How Windows is told to run the entry that the user chose."""

from fman.impl.system_context_menu.models import MenuRequest, Modifiers, \
	TargetKind
from typing import Optional

import ctypes
import ctypes.wintypes
import ntpath
import win32con

_CMIC_MASK_NOASYNC = 0x100
_CMIC_MASK_UNICODE = 0x4000
_CMIC_MASK_SHIFT_DOWN = 0x10000000
_CMIC_MASK_PTINVOKE = 0x20000000
_CMIC_MASK_CONTROL_DOWN = 0x40000000

class CommandInfo(ctypes.Structure):
	"""CMINVOKECOMMANDINFOEX. The verbs are offsets instead of names."""
	_fields_ = (
		('cbSize', ctypes.wintypes.DWORD),
		('fMask', ctypes.wintypes.DWORD),
		('hwnd', ctypes.wintypes.HWND),
		('lpVerb', ctypes.c_void_p),
		('lpParameters', ctypes.c_char_p),
		('lpDirectory', ctypes.c_char_p),
		('nShow', ctypes.c_int),
		('dwHotKey', ctypes.wintypes.DWORD),
		('hIcon', ctypes.wintypes.HANDLE),
		('lpTitle', ctypes.c_char_p),
		('lpVerbW', ctypes.c_void_p),
		('lpParametersW', ctypes.c_wchar_p),
		('lpDirectoryW', ctypes.c_wchar_p),
		('lpTitleW', ctypes.c_wchar_p),
		('ptInvoke', ctypes.wintypes.POINT)
	)

def get_pressed_modifiers() -> Modifiers:
	"""As of the last key or click that this thread handled."""
	result = Modifiers.NONE
	for key, modifier in (
		(win32con.VK_SHIFT, Modifiers.SHIFT),
		(win32con.VK_CONTROL, Modifiers.CONTROL)
	):
		if ctypes.windll.user32.GetKeyState(key) & 0x8000:
			result |= modifier
	return result

def create_command_info(
	request: MenuRequest, offset: int, owner: int, modifiers: Modifiers
) -> CommandInfo:
	directory = request.target.paths[0]
	if request.target.kind == TargetKind.ITEMS:
		directory = ntpath.dirname(directory)
	# The helper may exit soon after the call, so do not return too early.
	flags = _CMIC_MASK_UNICODE | _CMIC_MASK_PTINVOKE | _CMIC_MASK_NOASYNC
	if Modifiers.SHIFT in modifiers:
		flags |= _CMIC_MASK_SHIFT_DOWN
	if Modifiers.CONTROL in modifiers:
		flags |= _CMIC_MASK_CONTROL_DOWN
	return CommandInfo(
		cbSize=ctypes.sizeof(CommandInfo), fMask=flags, hwnd=owner,
		lpVerb=offset, lpVerbW=offset, lpDirectoryW=directory,
		lpDirectory=_to_ansi(directory), nShow=win32con.SW_SHOWNORMAL,
		ptInvoke=request.position
	)

def _to_ansi(path: str) -> Optional[bytes]:
	"""For old extensions. None when it would name another directory."""
	try:
		return path.encode('mbcs')
	except UnicodeEncodeError:
		return None
