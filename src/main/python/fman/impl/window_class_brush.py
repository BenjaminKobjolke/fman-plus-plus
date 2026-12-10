"""Paint the theme's window color where Windows shows a window not yet drawn.

Before Qt paints a window, for example while restoring it from minimized,
Windows fills it with the background brush of its native window class. Qt
registers that class with a white system brush, which flashes in a dark theme
(upstream issue mherrmann/fman#739). fman's main window and its dialogs share
the class, so one brush in the theme's `window_bg` covers them all.
"""

import ctypes
import logging

from fbs_runtime.platform import is_windows
from PyQt5.QtGui import QColor


GCLP_HBRBACKGROUND = -10
_LOG = logging.getLogger(__name__)
# The brush this module created and set last. Never the brush Qt registered
# the class with: that is a system brush, which must not be deleted.
_held_brush = None

if is_windows():
	_gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
	_user32 = ctypes.WinDLL('user32', use_last_error=True)
	_create_solid_brush = _gdi32.CreateSolidBrush
	_create_solid_brush.argtypes = [ctypes.c_uint32]
	_create_solid_brush.restype = ctypes.c_void_p
	_delete_object = _gdi32.DeleteObject
	_delete_object.argtypes = [ctypes.c_void_p]
	_delete_object.restype = ctypes.c_int
	_set_class_long_ptr = _user32.SetClassLongPtrW
	_set_class_long_ptr.argtypes = \
		[ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
	_set_class_long_ptr.restype = ctypes.c_void_p


def set_window_class_background(hwnd: int, color: QColor) -> None:
	"""Make the class of window `hwnd` fill undrawn areas with `color`."""
	global _held_brush
	if not is_windows():
		return
	colorref = color.red() | color.green() << 8 | color.blue() << 16
	brush = _create_solid_brush(colorref)
	if not brush:
		_LOG.warning('Could not create the window class background brush.')
		return
	ctypes.set_last_error(0)
	previous = _set_class_long_ptr(hwnd, GCLP_HBRBACKGROUND, brush)
	error = ctypes.get_last_error()
	if not previous and error:
		_delete_object(brush)
		_LOG.warning(
			'Could not set the window class background brush (error %d).',
			error,
		)
		return
	if _held_brush:
		_delete_object(_held_brush)
	_held_brush = brush
