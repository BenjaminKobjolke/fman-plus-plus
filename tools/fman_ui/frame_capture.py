"""Capture the fman window from the Windows desktop with GDI."""

import ctypes
from ctypes import byref, create_string_buffer
from ctypes.wintypes import BOOL, DWORD, HWND, LONG, POINT, RECT
from dataclasses import dataclass
import math
import os
import struct
from typing import Any, Callable
import zlib

from native_dialogs import windows_for_pids


BI_RGB = 0
DIB_RGB_COLORS = 0
SRCCOPY = 0x00CC0020
SWP_NOACTIVATE = 0x0010
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
WM_SYSCOMMAND = 0x0112
SC_RESTORE = 0xF120

# The driver's call into fman's automation endpoint: (session, method, path[, body]).
ApiCall = Callable[..., dict[str, Any]]


class BITMAPINFOHEADER(ctypes.Structure):
	_fields_ = [
		('biSize', DWORD), ('biWidth', LONG), ('biHeight', LONG),
		('biPlanes', ctypes.c_ushort), ('biBitCount', ctypes.c_ushort),
		('biCompression', DWORD), ('biSizeImage', DWORD),
		('biXPelsPerMeter', LONG),
		('biYPelsPerMeter', LONG), ('biClrUsed', DWORD), ('biClrImportant', DWORD),
	]


class RGBQUAD(ctypes.Structure):
	_fields_ = [
		('rgbBlue', ctypes.c_ubyte), ('rgbGreen', ctypes.c_ubyte),
		('rgbRed', ctypes.c_ubyte), ('rgbReserved', ctypes.c_ubyte),
	]


class BITMAPINFO(ctypes.Structure):
	_fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', RGBQUAD * 1)]


@dataclass(frozen=True)
class CapturedFrame:
	width: int
	height: int
	bgra: bytes


def require_windows() -> None:
	if os.name != 'nt':
		raise RuntimeError('Frame bursts are available only on Windows.')


def brightness_stats(bgra: bytes, width: int,
		height: int) -> tuple[float, float]:
	"""Return mean and standard deviation from a sparse sample of pixels."""
	total = width * height
	stride = max(1, total // 10000)
	values = []
	for pixel in range(0, total, stride):
		blue, green, red = bgra[pixel * 4:pixel * 4 + 3]
		values.append(.114 * blue + .587 * green + .299 * red)
	mean = sum(values) / len(values)
	spread = math.sqrt(sum((value - mean) ** 2 for value in values) / len(values))
	return mean, spread


def write_png(width: int, height: int, bgra: bytes) -> bytes:
	"""Encode a 32-bit BGRA frame as a PNG using only the standard library."""
	rows = []
	for y in range(height):
		row = bgra[y * width * 4:(y + 1) * width * 4]
		rgb = bytearray()
		for offset in range(0, len(row), 4):
			blue, green, red, _alpha = row[offset:offset + 4]
			rgb.extend((red, green, blue))
		rows.append(b'\x00' + rgb)

	def chunk(name: bytes, data: bytes) -> bytes:
		return (struct.pack('>I', len(data)) + name + data
			+ struct.pack('>I', zlib.crc32(name + data) & 0xffffffff))

	header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
	return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
		+ chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))


def restore_window(hwnd: int) -> None:
	user32 = ctypes.WinDLL('user32', use_last_error=True)
	user32.PostMessageW.argtypes = [HWND, ctypes.c_uint, ctypes.c_size_t,
		ctypes.c_ssize_t]
	user32.PostMessageW.restype = BOOL
	if not user32.PostMessageW(hwnd, WM_SYSCOMMAND, SC_RESTORE, 0):
		raise ctypes.WinError(ctypes.get_last_error())


def prepare_capture(session: dict[str, Any],
		api: ApiCall) -> 'WindowCapture':
	require_windows()
	# Window coordinates and screen pixels must use the same per-monitor scale.
	user32 = ctypes.WinDLL('user32', use_last_error=True)
	try:
		ctypes.WinDLL('shcore').SetProcessDpiAwareness(2)
	except (AttributeError, OSError):
		user32.SetProcessDPIAware()
	snapshot = api(session, 'GET', '/v1/native-windows')
	title = snapshot.get('window_title')
	pid = session.get('fman_pid') or session.get('pid')
	window = next((candidate for candidate in windows_for_pids({pid})
		if candidate.title == title), None)
	if window is None:
		raise RuntimeError('Could not find fman\'s visible main window.')
	return WindowCapture(window.hwnd, pid, user32, ctypes.WinDLL('gdi32',
		use_last_error=True))


class WindowCapture:
	def __init__(self, hwnd: int, pid: int, user32: ctypes.WinDLL,
			gdi32: ctypes.WinDLL) -> None:
		self.hwnd, self.pid = int(hwnd), int(pid)
		self.user32, self.gdi32 = user32, gdi32
		self.user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(RECT)]
		self.user32.GetWindowRect.restype = BOOL
		self.user32.SetWindowPos.argtypes = [HWND, HWND, ctypes.c_int,
			ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
		self.user32.SetWindowPos.restype = BOOL
		self.user32.WindowFromPoint.argtypes = [POINT]
		self.user32.WindowFromPoint.restype = HWND
		self.user32.GetWindowThreadProcessId.argtypes = [HWND,
			ctypes.POINTER(DWORD)]
		self.user32.GetWindowThreadProcessId.restype = DWORD
		self.user32.GetDC.argtypes = [HWND]
		self.user32.GetDC.restype = ctypes.c_void_p
		self.user32.ReleaseDC.argtypes = [HWND, ctypes.c_void_p]
		self.user32.ReleaseDC.restype = ctypes.c_int
		self.gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
		self.gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
		self.gdi32.CreateCompatibleBitmap.argtypes = [
			ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
		self.gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
		self.gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
		self.gdi32.SelectObject.restype = ctypes.c_void_p
		self.gdi32.BitBlt.argtypes = [
			ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
			ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, DWORD]
		self.gdi32.BitBlt.restype = BOOL
		self.gdi32.GetDIBits.argtypes = [
			ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
			ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), ctypes.c_uint]
		self.gdi32.GetDIBits.restype = ctypes.c_int
		self.gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
		self.gdi32.DeleteObject.restype = BOOL
		self.gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
		self.gdi32.DeleteDC.restype = BOOL

	def _rect(self) -> tuple[int, int, int, int]:
		rect = RECT()
		if not self.user32.GetWindowRect(self.hwnd, byref(rect)):
			raise ctypes.WinError(ctypes.get_last_error())
		width, height = rect.right - rect.left, rect.bottom - rect.top
		if width <= 0 or height <= 0:
			raise RuntimeError('fman main window has no visible area.')
		return rect.left, rect.top, width, height

	def set_topmost(self, enabled: bool) -> None:
		after = HWND_TOPMOST if enabled else HWND_NOTOPMOST
		if not self.user32.SetWindowPos(self.hwnd, after, 0, 0, 0, 0,
				SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
			raise ctypes.WinError(ctypes.get_last_error())

	def covered(self) -> bool:
		left, top, width, height = self._rect()
		point = POINT(left + width // 2, top + height // 2)
		hwnd = self.user32.WindowFromPoint(point)
		pid = DWORD()
		self.user32.GetWindowThreadProcessId(hwnd, byref(pid))
		return pid.value != self.pid

	def grab(self) -> CapturedFrame:
		# Qt's grab() never includes the Windows class brush behind an undrawn window.
		left, top, width, height = self._rect()
		screen_dc = self.user32.GetDC(None)
		memory_dc = self.gdi32.CreateCompatibleDC(screen_dc)
		bitmap = self.gdi32.CreateCompatibleBitmap(screen_dc, width, height)
		old_bitmap = self.gdi32.SelectObject(memory_dc, bitmap)
		try:
			if not self.gdi32.BitBlt(memory_dc, 0, 0, width, height, screen_dc,
					left, top, SRCCOPY):
				raise ctypes.WinError(ctypes.get_last_error())
			info = BITMAPINFO()
			info.bmiHeader = BITMAPINFOHEADER(
				ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32,
				BI_RGB, width * height * 4, 0, 0, 0, 0)
			pixels = create_string_buffer(width * height * 4)
			# GetDIBits requires the bitmap not to be selected into any DC.
			self.gdi32.SelectObject(memory_dc, old_bitmap)
			if self.gdi32.GetDIBits(screen_dc, bitmap, 0, height, pixels,
					byref(info), DIB_RGB_COLORS) != height:
				raise RuntimeError('Could not read the captured frame pixels.')
			return CapturedFrame(width, height, pixels.raw)
		finally:
			self.gdi32.SelectObject(memory_dc, old_bitmap)
			self.gdi32.DeleteObject(bitmap)
			self.gdi32.DeleteDC(memory_dc)
			self.user32.ReleaseDC(None, screen_dc)
