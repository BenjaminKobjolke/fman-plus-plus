"""Verify dialog label size hints with an isolated offscreen QApplication."""

from unittest import TestCase
from unittest.mock import patch

from PyQt5.QtCore import QRect
from PyQt5.QtGui import QFont, QScreen
from PyQt5.QtWidgets import QApplication, QLabel, QMainWindow

from fman.impl.wrapped_label import WrappedLabel


_SCREEN = QRect(0, 0, 2400, 1200)
_PARAGRAPH = 'A long alert message is easier to read when wrapped. ' * 16


class WrappedLabelTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.enterContext(patch.object(QScreen, 'availableGeometry',
			return_value=_SCREEN))
		self.window = QMainWindow()
		self.window.resize(1200, 800)
		self.addCleanup(self.window.deleteLater)

	def test_long_text_wraps_at_sixty_characters(self):
		label = self._label(_PARAGRAPH)
		hint = label.sizeHint()
		self.assertTrue(label.wordWrap())
		self.assertEqual(self._wrap_width(label), hint.width())
		self.assertEqual(label.heightForWidth(hint.width()), hint.height())
		self.assertGreater(hint.height(), label.fontMetrics().height())

	def test_text_widens_to_fit_a_short_main_window(self):
		self.window.resize(1200, 210)
		label = self._label(_PARAGRAPH)
		hint = label.sizeHint()
		self.assertGreater(hint.width(), self._wrap_width(label))
		self.assertLessEqual(hint.height(), int(self.window.height() * .8))

	def test_screen_cap_holds_when_text_cannot_fit(self):
		self.window.resize(_SCREEN.width(), 120)
		label = self._label(_PARAGRAPH * 4)
		hint = label.sizeHint()
		self.assertEqual(_SCREEN.width() // 2, hint.width())
		self.assertEqual(label.heightForWidth(hint.width()), hint.height())

	def test_text_leaves_room_in_a_window_smaller_than_the_screen(self):
		self.window.resize(1000, 120)
		hint = self._label(_PARAGRAPH * 4).sizeHint()
		self.assertEqual(800, hint.width())

	def test_short_text_retains_its_natural_width(self):
		label = self._label('Done.')
		plain = QLabel(label.text(), self.window)
		plain.setFont(label.font())
		self.assertEqual(plain.sizeHint(), label.sizeHint())

	def test_path_can_use_more_than_sixty_characters_up_to_the_cap(self):
		self.window.resize(_SCREEN.width(), 800)
		for folder_count in (5, 32):
			path = 'C:\\' + 'LongFolderName\\' * folder_count + 'Reports.txt'
			with self.subTest(path=path):
				label = self._label(path)
				self.assertEqual(
					min(label.fontMetrics().horizontalAdvance(path),
						_SCREEN.width() // 2),
					label.sizeHint().width()
				)

	def _label(self, text):
		label = WrappedLabel(text, self.window)
		font = QFont('Consolas')
		font.setPixelSize(12)
		label.setFont(font)
		return label

	def _wrap_width(self, label):
		return label.fontMetrics().horizontalAdvance('0') * 60
