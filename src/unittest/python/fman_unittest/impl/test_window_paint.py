"""Tests for composing fman's native windows into a desktop screenshot."""

from contextlib import suppress
from fbs_runtime.platform import is_windows
from fman.impl.scripting.window_paint import compose_screen, \
	print_window_image
from PyQt5.QtCore import QRect
from PyQt5.QtGui import QColor, QPixmap
from PyQt5.QtWidgets import QApplication
from unittest import TestCase, skipUnless
from unittest.mock import patch

if is_windows():
	import win32api
	import win32con
	import win32gui
	import win32process
	import win32ui


_APP = QApplication.instance() or QApplication([])


class WindowPaintTest(TestCase):
	def test_compose_screen_places_layers_in_screen_coordinates_and_order(self):
		background = QPixmap(100, 100)
		background.fill(QColor('red'))
		blue = QPixmap(20, 20)
		blue.fill(QColor('blue'))
		green = QPixmap(20, 20)
		green.fill(QColor('green'))
		layers = [
			(QRect(1010, 10, 20, 20), blue.toImage()),
			(QRect(1020, 20, 20, 20), green.toImage()),
		]

		result = compose_screen(background, QRect(1000, 0, 100, 100), layers)

		image = result.toImage()
		self.assertEqual(QColor('blue'), image.pixelColor(15, 15))
		self.assertEqual(QColor('green'), image.pixelColor(25, 25))
		self.assertEqual(QColor('red'), image.pixelColor(5, 5))


@skipUnless(is_windows(), 'Only Windows prints its windows')
class PrintWindowImageTest(TestCase):
	def test_releases_everything(self):
		window = win32gui.CreateWindowEx(
			win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_NOACTIVATE, 'STATIC',
			'', win32con.WS_POPUP | win32con.WS_VISIBLE, 0, 0, 50, 40, 0, 0,
			0, None
		)
		self.addCleanup(win32gui.DestroyWindow, window)
		image = print_window_image(window)
		self.assertEqual((50, 40), (image.width(), image.height()))
		self._assert_releases_everything(window)
		with patch.object(win32ui, 'CreateBitmap', _BitmapWithoutMemory):
			with self.assertRaisesRegex(win32ui.error, 'no memory'):
				print_window_image(window)
			self._assert_releases_everything(window)
		win32gui.ShowWindow(window, win32con.SW_HIDE)
		self.assertIsNone(print_window_image(window))
		self._assert_releases_everything(window)

	def _assert_releases_everything(self, window):
		before = _count_gdi_objects()
		for _ in range(50):
			with suppress(win32ui.error):
				print_window_image(window)
		# Other objects may come and go meanwhile.
		self.assertLess(_count_gdi_objects() - before, 25)


class _BitmapWithoutMemory:
	def CreateCompatibleBitmap(self, *_):
		raise win32ui.error('no memory')

	def GetHandle(self):
		return 0


def _count_gdi_objects():
	return win32process.GetGuiResources(
		win32api.GetCurrentProcess(), win32con.GR_GDIOBJECTS
	)
