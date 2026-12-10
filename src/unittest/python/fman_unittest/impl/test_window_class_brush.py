import ctypes
import os
from unittest import TestCase, skipUnless
from unittest.mock import patch

from PyQt5.QtGui import QColor

from fman.impl import window_class_brush
from fman.impl.window_class_brush import GCLP_HBRBACKGROUND, \
	set_window_class_background

_HWND = 1234
_SYSTEM_BRUSH = 7
_BS_SOLID = 0


@skipUnless(os.name == 'nt', 'window class brushes are Windows-only')
class SetWindowClassBackgroundTest(TestCase):
	def setUp(self):
		self.create = self._patch('_create_solid_brush')
		self.create.side_effect = [101, 102]
		self.set_class = self._patch('_set_class_long_ptr')
		self.set_class.side_effect = [_SYSTEM_BRUSH, 101]
		self.delete = self._patch('_delete_object')
		self._patch('_held_brush', None)

	def _patch(self, name, *value):
		patcher = patch.object(window_class_brush, name, *value)
		self.addCleanup(patcher.stop)
		return patcher.start()

	def test_sets_solid_brush_in_colorref_order(self):
		set_window_class_background(_HWND, QColor(0x12, 0x34, 0x56))
		self.create.assert_called_once_with(0x563412)
		self.set_class.assert_called_once_with(_HWND, GCLP_HBRBACKGROUND, 101)
		self.delete.assert_not_called()

	def test_second_call_deletes_the_first_brush_only(self):
		set_window_class_background(_HWND, QColor('#2b2b2b'))
		set_window_class_background(_HWND, QColor('#ffffff'))
		self.delete.assert_called_once_with(101)

	def test_failed_brush_creation_sets_nothing(self):
		self.create.side_effect = None
		self.create.return_value = None
		with self.assertLogs(window_class_brush.__name__, 'WARNING'):
			set_window_class_background(_HWND, QColor('#2b2b2b'))
		self.set_class.assert_not_called()

	def test_failed_set_deletes_new_brush_and_keeps_held_one(self):
		set_window_class_background(_HWND, QColor('#2b2b2b'))
		def fail(*_):
			ctypes.set_last_error(5)
			return None
		self.set_class.side_effect = fail
		with self.assertLogs(window_class_brush.__name__, 'WARNING'):
			set_window_class_background(_HWND, QColor('#ffffff'))
		self.delete.assert_called_once_with(102)
		self.assertEqual(101, window_class_brush._held_brush)


class _LogBrush(ctypes.Structure):
	_fields_ = [
		('lbStyle', ctypes.c_uint), ('lbColor', ctypes.c_uint32),
		('lbHatch', ctypes.c_size_t),
	]


@skipUnless(os.name == 'nt', 'window class brushes are Windows-only')
class SetWindowClassBackgroundIntegrationTest(TestCase):
	def test_class_brush_reads_back_as_theme_color(self):
		hwnd = self._create_window()
		with patch.object(window_class_brush, '_held_brush', None):
			set_window_class_background(hwnd, QColor('#2b2b2b'))
		user32 = ctypes.WinDLL('user32', use_last_error=True)
		user32.GetClassLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
		user32.GetClassLongPtrW.restype = ctypes.c_void_p
		brush = user32.GetClassLongPtrW(hwnd, GCLP_HBRBACKGROUND)
		self.assertTrue(brush)
		gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
		gdi32.GetObjectW.argtypes = \
			[ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
		# No DeleteObject: UnregisterClass deletes the class brush itself.
		log_brush = _LogBrush()
		size = ctypes.sizeof(log_brush)
		self.assertEqual(
			size, gdi32.GetObjectW(brush, size, ctypes.byref(log_brush))
		)
		self.assertEqual(_BS_SOLID, log_brush.lbStyle)
		self.assertEqual(0x2b2b2b, log_brush.lbColor)

	def _create_window(self):
		# A class of our own: changing a system class's brush would leak
		# into every window of the test process.
		import win32api
		import win32gui
		instance = win32api.GetModuleHandle(None)
		window_class = win32gui.WNDCLASS()
		window_class.lpszClassName = 'FmanBrushTest%d' % os.getpid()
		window_class.lpfnWndProc = win32gui.DefWindowProc
		window_class.hInstance = instance
		win32gui.RegisterClass(window_class)
		self.addCleanup(
			win32gui.UnregisterClass, window_class.lpszClassName, instance
		)
		hwnd = win32gui.CreateWindow(
			window_class.lpszClassName, 'test', 0, 0, 0, 10, 10,
			0, 0, instance, None
		)
		self.addCleanup(win32gui.DestroyWindow, hwnd)
		return hwnd
