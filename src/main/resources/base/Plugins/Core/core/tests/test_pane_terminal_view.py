import unittest
from unittest.mock import Mock, patch

import pyte
from PyQt5.QtWidgets import QApplication

from core.commands import pane_view
from core.pane_terminal.snapshot import TerminalSnapshot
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


class PaneTerminalSnapshotTest(unittest.TestCase):

	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def make_view(self, cwd='C:/work'):
		with patch('core.pane_terminal.view.TerminalSession') as session_type:
			session_type.return_value.pid = 1234
			session_type.return_value.cwd.return_value = cwd or ''
			session_type.return_value.last_cwd = ''
			view = PaneTerminalView(
				None, 'file:///C:/work', '#101010', '#eeeeee', lambda: None
			)
		return view

	def test_terminal_state_reports_rendered_rows_unicode_cursor_and_size(self):
		view = self.make_view()
		view._screen.resize(lines=3, columns=12)
		view._stream.feed('hello 雪\r\nsecond'.encode('utf-8'))
		view._screen.cursor.x = 6
		view._screen.cursor.y = 2

		snapshot = view.terminal_state()

		self.assertIsInstance(snapshot, TerminalSnapshot)
		self.assertEqual(1234, snapshot.shell_pid)
		self.assertEqual('C:/work', snapshot.cwd)
		self.assertEqual((12, 3), (snapshot.columns, snapshot.lines))
		self.assertEqual((6, 2), (snapshot.cursor_column, snapshot.cursor_row))
		self.assertEqual(('hello 雪', 'second', ''), snapshot.rows)
		self.assertFalse(snapshot.truncated)

	def test_terminal_state_tracks_widget_resize(self):
		view = self.make_view()
		view.resize(view._cell_width * 16, view._cell_height * 5)
		view.show()
		self.app.processEvents()
		self.addCleanup(view.close)

		snapshot = view.terminal_state()

		self.assertEqual((16, 5), (snapshot.columns, snapshot.lines))

	def test_terminal_state_distinguishes_blank_screen_from_missing_cwd(self):
		view = self.make_view(cwd=None)
		view._screen.resize(lines=2, columns=8)

		snapshot = view.terminal_state()

		self.assertIsNone(snapshot.cwd)
		self.assertEqual(('', ''), snapshot.rows)
		self.assertEqual(1234, snapshot.shell_pid)

	def test_terminal_state_limits_screen_text_without_losing_row_boundaries(self):
		view = self.make_view()
		view._screen.resize(lines=3, columns=30000)
		view._screen.buffer[0] = {
			column: pyte.screens.Char(data='雪')
			for column in range(30000)
		}

		snapshot = view.terminal_state()

		self.assertLessEqual(
			sum(len(row.encode('utf-8')) for row in snapshot.rows)
			+ max(0, len(snapshot.rows) - 1),
			64 * 1024,
		)
		self.assertTrue(snapshot.truncated)
		self.assertEqual(1, len(snapshot.rows))
		self.assertTrue(snapshot.rows[0].startswith('雪'))


class PaneTerminalFontSizeTest(unittest.TestCase):

	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def make_view(self, font_size=None):
		with patch('core.pane_terminal.view.TerminalSession'):
			return PaneTerminalView(
				None, 'file:///C:/work', '#101010', '#eeeeee', lambda: None,
				font_size,
			)

	def test_opens_at_given_size(self):
		self.assertEqual(20, self.make_view(20)._font.pointSize())

	def test_bigger_font_fits_fewer_rows_and_resizes_shell(self):
		view = self.make_view(10)
		view.resize(400, 300)
		view._fit_grid()
		lines, height = view._screen.lines, view._cell_height
		view.set_font_size(30)
		self.assertGreater(view._cell_height, height)
		self.assertLess(view._screen.lines, lines)
		view._session.resize.assert_called_with(
			view._screen.columns, view._screen.lines
		)


class ApplyPaneFontSizeToTerminalTest(unittest.TestCase):

	def setUp(self):
		previous = pane_view._base_pane_font_size
		self.addCleanup(setattr, pane_view, '_base_pane_font_size', previous)
		pane_view._base_pane_font_size = 9
		self.terminal = Mock(spec=PaneTerminalView)
		self.pane = Mock()
		self.pane.get_mounted_widget.return_value = self.terminal

	def test_zoom_resizes_terminal(self):
		pane_view._apply_pane_font_size(self.pane, 16)
		self.terminal.set_font_size.assert_called_once_with(16)

	def test_reset_returns_terminal_to_theme_size(self):
		pane_view._apply_pane_font_size(self.pane, None)
		self.terminal.set_font_size.assert_called_once_with(9)
