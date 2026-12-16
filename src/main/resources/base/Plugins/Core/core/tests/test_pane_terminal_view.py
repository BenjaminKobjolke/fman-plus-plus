import unittest
from unittest.mock import patch

from PyQt5.QtWidgets import QApplication

from core.pane_terminal.view import PaneTerminalView


class PaneTerminalViewColorsTest(unittest.TestCase):

	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def make_view(self):
		with patch('core.pane_terminal.view.TerminalSession'):
			return PaneTerminalView(
				None, 'file:///C:/work', '#101010', '#eeeeee', lambda: None
			)

	def test_maps_named_and_bright_ansi_colors(self):
		view = self.make_view()
		self.assertEqual(view._cell_color('red', view._fg).name(), '#cd0000')
		self.assertEqual(view._cell_color('brightblue', view._fg).name(), '#5c5cff')

	def test_maps_256_and_truecolor_values(self):
		view = self.make_view()
		self.assertEqual(view._cell_color('ff00aa', view._fg).name(), '#ff00aa')
		self.assertEqual(view._cell_color('#12ab34', view._fg).name(), '#12ab34')

	def test_repaint_keeps_rows_that_did_not_change(self):
		view = self.make_view()
		view.resize(200, 100)
		view.grab()
		view._stream.feed(b'\x1b[41mAB\x1b[0m\r\n')
		view.grab()
		view._stream.feed(b'x')
		image = view.grab().toImage()
		self.assertEqual(image.pixelColor(1, 1).name(), '#cd0000')
