"""Which images of its native menus a recording accepts."""

from dataclasses import replace
from fman.impl import demo_system_context_menu_capture
from fman.impl.demo_system_context_menu_capture import WindowImage, \
	capture_menus
from fman.impl.demo_system_context_menu_windows import MenuObservation, \
	RecordedMenus
from fman_unittest.impl.test_demo_system_context_menu import FMAN, \
	RecordedMenusCase
from PyQt5.QtCore import QRect
from PyQt5.QtGui import QColor, QImage
from PyQt5.QtWidgets import QApplication
from threading import Event, current_thread
from time import sleep
from unittest.mock import patch

_APP = QApplication.instance() or QApplication([])

ROOT_RECT = QRect(-30, 100, 40, 60)
CHILD_RECT = QRect(5, 90, 50, 20)
SENTINEL = QColor('white')


class CaptureMenusTest(RecordedMenusCase):
	def setUp(self):
		super().setUp()
		self.menus, self.root = self.show_root()
		self.child = self.run_steps(self.menus.open_windows_menu(self.root))
		self.images = {
			self.root.window: _paint(ROOT_RECT, 'red'),
			self.child.window: _paint(CHILD_RECT, 'blue')
		}
		self.read = []

	def create(self):
		# With a real clock, because the images come from a real thread.
		return RecordedMenus(self.windows, FMAN)

	def test_single_menu(self):
		capture = self.run_steps(self._capture(self.root))
		self.assertEqual((ROOT_RECT,), capture.rects)
		self.assertFalse(capture.is_composition)
		self.assertEqual(
			self.images[self.root.window].image,
			_load(capture).convertToFormat(QImage.Format_RGB32)
		)

	def test_composition_keeps_positions_and_shows_the_child_above(self):
		capture = self.run_steps(self._capture(self.root, self.child))
		self.assertEqual((ROOT_RECT, CHILD_RECT), capture.rects)
		self.assertTrue(capture.is_composition)
		image = _load(capture)
		self.assertEqual((85, 70), (image.width(), image.height()))
		def get_color(x, y):
			return image.pixelColor(x + 30, y - 90)
		self.assertEqual(SENTINEL, get_color(-30, 100))
		self.assertEqual(SENTINEL, get_color(5, 90))
		self.assertEqual(QColor('red'), get_color(4, 105))
		self.assertEqual(QColor('blue'), get_color(9, 105))
		self.assertEqual(QColor('red'), get_color(9, 110))
		# Nothing was captured there, and the image must not suggest it.
		self.assertEqual(0, get_color(-30, 90).alpha())

	def test_menu_that_windows_does_not_draw(self):
		self.images[self.child.window] = None
		self.assert_fails(
			MenuObservation.CAPTURE_FAILED,
			self._capture(self.root, self.child)
		)

	def test_waits_until_the_menu_is_painted(self):
		blank, partial, complete = (
			_paint(ROOT_RECT, color) for color in ('white', 'red', 'blue')
		)
		remaining = [blank, blank, partial, complete, complete]
		capture = self.run_steps(capture_menus(
			self.menus, (self.root,), lambda _: remaining.pop(0)
		))
		self.assertEqual([], remaining)
		self.assertEqual(QColor('blue'), _load(capture).pixelColor(5, 5))

	@patch.object(demo_system_context_menu_capture, '_PAINT_SECONDS', .1)
	def test_image_without_content(self):
		blank = QImage(40, 60, QImage.Format_RGB32)
		blank.fill(QColor('black'))
		for image in blank, QImage():
			with self.subTest(image.isNull()):
				self.images[self.root.window] = WindowImage(ROOT_RECT, image)
				self.assert_fails(
					MenuObservation.CAPTURE_EMPTY, self._capture(self.root)
				)

	def test_closed_or_foreign_menu_is_not_read(self):
		self.windows.open.remove(self.child.menu)
		for popup in self.child, replace(self.root, window=999):
			with self.subTest(popup):
				self.assert_fails(
					MenuObservation.MENU_MISSING, self._capture(popup)
				)
		self.assertEqual([], self.read)

	def test_menu_that_closes_meanwhile(self):
		def read_image(window):
			self.windows.open.clear()
			return self.images[window]
		self.assert_fails(
			MenuObservation.MENU_MISSING,
			capture_menus(self.menus, (self.root,), read_image)
		)

	def test_blocked_helper_does_not_block_the_caller(self):
		is_released = Event()
		self.addCleanup(is_released.set)
		threads = []
		def read_image(window):
			threads.append(current_thread())
			is_released.wait()
			return self.images[window]
		menus = super().create()
		# The same menu, which is no new one for this object.
		menus.owner = self.menus.owner
		self.assert_fails(
			MenuObservation.CAPTURE_TIMED_OUT,
			capture_menus(menus, (self.root,), read_image)
		)
		self.assertGreaterEqual(self.now, 100)
		thread, = threads
		# It must not keep fman from exiting.
		self.assertTrue(thread.daemon)
		self.assertIsNot(current_thread(), thread)

	def test_unexpected_error_is_not_hidden(self):
		def read_image(_):
			raise ZeroDivisionError
		with self.assertRaises(ZeroDivisionError):
			self.run_steps(
				capture_menus(self.menus, (self.root,), read_image)
			)

	def run_steps(self, steps, on_step=lambda: sleep(.001)):
		return super().run_steps(steps, on_step)

	def _capture(self, *popups):
		def read_image(window):
			self.read.append(window)
			return self.images[window]
		return capture_menus(self.menus, popups, read_image)


def _paint(rect, color):
	image = QImage(rect.size(), QImage.Format_RGB32)
	image.fill(QColor(color))
	image.setPixelColor(0, 0, SENTINEL)
	return WindowImage(rect, image)


def _load(capture):
	return QImage.fromData(capture.png, 'PNG')
