"""Helpers for hiding the Windows caption without removing its native frame."""

from fbs_runtime.platform import is_windows

if is_windows():
	import ctypes
	from ctypes import wintypes

WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
HTCLIENT = 1
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT = 10, 11, 12, 13, 14
HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 15, 16, 17
SM_CXSIZEFRAME = 32
SM_CXPADDEDBORDER = 92
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER = 0x0001, 0x0002, 0x0004
SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x0010, 0x0020


def nccalcsize(rect, maximized, border):
	"""Return the client rect for a hidden caption, inset when maximized."""
	if not maximized:
		return rect
	left, top, right, bottom = rect
	return left + border, top + border, right - border, bottom - border


# Keyed by (vertical, horizontal) edge: -1 top/left, 0 neither, 1 bottom/right.
_HIT_CODES = {
	(-1, -1): HTTOPLEFT, (-1, 0): HTTOP, (-1, 1): HTTOPRIGHT,
	(0, -1): HTLEFT, (0, 1): HTRIGHT,
	(1, -1): HTBOTTOMLEFT, (1, 0): HTBOTTOM, (1, 1): HTBOTTOMRIGHT
}


def _edge(pos, low, high, border):
	if pos - low < border:
		return -1
	if high - pos <= border:
		return 1
	return 0


def hit_test(x, y, rect, border):
	"""Return a native resize hit code for a point near the window edge."""
	if border <= 0:
		return None
	left, top, right, bottom = rect
	if not (left <= x < right and top <= y < bottom):
		return None
	return _HIT_CODES.get(
		(_edge(y, top, bottom, border), _edge(x, left, right, border))
	)


def handle_native_event(message):
	"""Return the result for a hidden-caption message, or None to pass it on."""
	native = native_message(message)
	# From the message, not winId(): during CreateWindowEx Qt has no handle
	# yet, and winId() would re-create the window and recurse.
	hwnd = native.hWnd
	if native.message == WM_NCCALCSIZE and native.wParam:
		update_nccalcsize(native.lParam, is_maximized(hwnd), border_size(hwnd))
		return 0
	if native.message == WM_NCHITTEST and not is_maximized(hwnd):
		x, y = point_from_lparam(native.lParam)
		return hit_test(x, y, window_rect(hwnd), border_size(hwnd))
	return None


def border_size(hwnd):
	hwnd = ctypes.c_void_p(hwnd)
	dpi = ctypes.windll.user32.GetDpiForWindow(hwnd)
	return ctypes.windll.user32.GetSystemMetricsForDpi(SM_CXSIZEFRAME, dpi) + \
		ctypes.windll.user32.GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi)


def refresh_frame(hwnd):
	ctypes.windll.user32.SetWindowPos(
		ctypes.c_void_p(hwnd), 0, 0, 0, 0, 0,
		SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
		SWP_NOACTIVATE
	)


def update_nccalcsize(lparam, maximized, border):
	"""Update NCCALCSIZE_PARAMS.rgrc[0] for WM_NCCALCSIZE."""
	params = ctypes.cast(
		lparam, ctypes.POINTER(wintypes.RECT * 3)
	).contents
	rect = params[0]
	left, top, right, bottom = nccalcsize(
		(rect.left, rect.top, rect.right, rect.bottom), maximized, border
	)
	if maximized:
		rect.left, rect.top = left, top
		rect.right, rect.bottom = right, bottom


def native_message(message):
	return ctypes.cast(
		int(message), ctypes.POINTER(wintypes.MSG)
	).contents


def window_rect(hwnd):
	rect = wintypes.RECT()
	ctypes.windll.user32.GetWindowRect(
		ctypes.c_void_p(hwnd), ctypes.byref(rect)
	)
	return rect.left, rect.top, rect.right, rect.bottom


def is_maximized(hwnd):
	return bool(ctypes.windll.user32.IsZoomed(ctypes.c_void_p(hwnd)))


def point_from_lparam(lparam):
	return ctypes.c_short(lparam & 0xFFFF).value, \
		ctypes.c_short((lparam >> 16) & 0xFFFF).value
