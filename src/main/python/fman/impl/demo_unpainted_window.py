"""Demo steps that show what Windows paints before Qt draws fman's window.

While Windows restores a minimized window, it fills it with the background
brush of its native window class until Qt paints (#19799, upstream
mherrmann/fman#739). Qt's own stills never show that brush. A window of fman's
class that Qt does not own is painted by DefWindowProc with that brush alone,
so a still of it shows exactly the color of that gap.
"""

from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import logging

from fbs_runtime.platform import is_windows


@dataclass(frozen=True)
class ShowUnpaintedWindow:
	"""Cover the main window with an unpainted window of its class and \
	take a still of it named `name`."""

	name: str


@dataclass(frozen=True)
class CloseUnpaintedWindow:
	"""Destroy the window ShowUnpaintedWindow opened."""


GCLP_HMODULE = -16
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_EX_TOPMOST = 0x8
WS_EX_TOOLWINDOW = 0x80
WS_EX_NOACTIVATE = 0x08000000
_CLASS_NAME_LENGTH = 256
_LOG = logging.getLogger(__name__)

if is_windows():
	_user32 = ctypes.WinDLL('user32', use_last_error=True)
	_get_class_name = _user32.GetClassNameW
	_get_class_name.argtypes = \
		[ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
	_get_class_name.restype = ctypes.c_int
	_get_class_long_ptr = _user32.GetClassLongPtrW
	_get_class_long_ptr.argtypes = [ctypes.c_void_p, ctypes.c_int]
	_get_class_long_ptr.restype = ctypes.c_void_p
	_get_window_rect = _user32.GetWindowRect
	_get_window_rect.argtypes = \
		[ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
	_get_window_rect.restype = wintypes.BOOL
	_create_window_ex = _user32.CreateWindowExW
	_create_window_ex.argtypes = [
		wintypes.DWORD, ctypes.c_wchar_p, ctypes.c_wchar_p, wintypes.DWORD,
		ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
		ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
	]
	_create_window_ex.restype = ctypes.c_void_p
	_update_window = _user32.UpdateWindow
	_update_window.argtypes = [ctypes.c_void_p]
	_destroy_window = _user32.DestroyWindow
	_destroy_window.argtypes = [ctypes.c_void_p]


def show_unpainted_window(source_hwnd: int) -> int | None:
	"""Open an unpainted window of `source_hwnd`'s class over it."""
	if not is_windows():
		return None
	class_name = ctypes.create_unicode_buffer(_CLASS_NAME_LENGTH)
	rect = wintypes.RECT()
	if not _get_class_name(source_hwnd, class_name, _CLASS_NAME_LENGTH) \
			or not _get_window_rect(source_hwnd, ctypes.byref(rect)):
		_LOG.warning(
			'Could not read the class of window %s (error %d).',
			source_hwnd, ctypes.get_last_error(),
		)
		return None
	hwnd = _create_window_ex(
		WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
		class_name.value, '', WS_POPUP | WS_VISIBLE,
		rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top,
		None, None, _get_class_long_ptr(source_hwnd, GCLP_HMODULE), None,
	)
	if not hwnd:
		_LOG.warning(
			'Could not open an unpainted window of class %s (error %d).',
			class_name.value, ctypes.get_last_error(),
		)
		return None
	_update_window(hwnd)
	return hwnd


def close_unpainted_window(hwnd: int) -> None:
	_destroy_window(hwnd)
