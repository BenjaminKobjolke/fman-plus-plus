import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from core.key_bindings import format_shortcut_hint
from core.settings import SETTINGS_FILE
from core.textviewer import show_text_viewer
from core.textviewer_cursor import go_to_line
from core.textviewer_lines import (
	gutter_digits, parse_line_number, GO_TO_LINE_COMMAND, SETTING_KEY,
	TOGGLE_COMMAND,
)
from core.tests.test_textviewer_integration import _Pane
from fman.url import as_url
from pathlib import Path
from PyQt5.QtWidgets import QApplication
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch


_APP = QApplication.instance() or QApplication([])


class PureFunctionsTest(TestCase):
	def test_gutter_digits(self):
		self.assertEqual(1, gutter_digits(0))
		self.assertEqual(1, gutter_digits(9))
		self.assertEqual(2, gutter_digits(10))
		self.assertEqual(3, gutter_digits(999))
		self.assertEqual(4, gutter_digits(1000))

	def test_parse_line_number(self):
		self.assertEqual(12, parse_line_number(' 12 '))
		self.assertIsNone(parse_line_number(''))
		self.assertIsNone(parse_line_number('abc'))
		self.assertIsNone(parse_line_number('1.5'))


class ViewerLineNumbersTest(TestCase):
	def setUp(self):
		self.saved = []
		self.setting = True
		for name, replacement in {
			'get_setting': lambda *_args: self.setting,
			'save_setting': lambda *args: self.saved.append(args),
		}.items():
			patcher = patch('core.textviewer_lines.' + name, replacement)
			patcher.start()
			self.addCleanup(patcher.stop)
		folder = TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.path = Path(folder.name) / 'lines.txt'
		self.path.write_text(
			'\n'.join('line %d' % n for n in range(1, 10)), encoding='utf-8'
		)

	def _open(self):
		self.pane = _Pane()
		show_text_viewer(self.pane, as_url(str(self.path)))
		return self.pane._mounted

	def _margin(self, view):
		return view.viewportMargins().left()

	def test_setting_on_shows_the_gutter(self):
		view = self._open()
		self.assertFalse(view._lines._gutter.isHidden())
		self.assertGreater(self._margin(view), 0)

	def test_setting_off_hides_the_gutter(self):
		self.setting = False
		view = self._open()
		self.assertTrue(view._lines._gutter.isHidden())
		self.assertEqual(0, self._margin(view))

	def test_toggle_flips_saves_and_reports(self):
		view = self._open()
		view._lines.toggle()
		self.assertTrue(view._lines._gutter.isHidden())
		self.assertEqual(0, self._margin(view))
		self.assertEqual('Line numbers off', self.pane.status_messages[-1])
		view._lines.toggle()
		self.assertFalse(view._lines._gutter.isHidden())
		self.assertEqual('Line numbers on', self.pane.status_messages[-1])
		self.assertEqual(
			[(SETTINGS_FILE, SETTING_KEY, False), (SETTINGS_FILE, SETTING_KEY, True)],
			self.saved,
		)

	def test_gutter_grows_with_the_line_count(self):
		view = self._open()
		before = self._margin(view)
		view.setPlainText('\n'.join('x' for _ in range(10000)))
		self.assertGreater(self._margin(view), before)

	def test_gutter_grows_with_the_zoom(self):
		view = self._open()
		before = self._margin(view)
		view._apply_font_size(30)
		# Offscreen and never shown, Qt applies the style sheet on polish.
		view.ensurePolished()
		self.assertGreater(self._margin(view), before)

	def _go_to(self, view, text):
		with patch('core.textviewer_lines.show_input', return_value=text):
			view._lines.prompt_go_to_line()
		return view.textCursor()

	def test_go_to_line_places_the_cursor_without_selection(self):
		view = self._open()
		cursor = self._go_to(view, '3')
		self.assertEqual(2, cursor.blockNumber())
		self.assertEqual(0, cursor.positionInBlock())
		self.assertFalse(cursor.hasSelection())

	def test_go_to_line_clamps(self):
		view = self._open()
		self.assertEqual(0, self._go_to(view, '0').blockNumber())
		self.assertEqual(8, self._go_to(view, '99999').blockNumber())

	def test_go_to_line_rejects_text(self):
		view = self._open()
		self._go_to(view, '5')
		self.assertEqual(4, self._go_to(view, 'abc').blockNumber())
		self.assertEqual('Not a line number: abc', self.pane.status_messages[-1])

	def test_go_to_line_default_still_selects_the_line(self):
		view = self._open()
		go_to_line(view, 3)
		self.assertEqual('line 3', view.textCursor().selectedText())

	def _assert_listed(self, view):
		actions = {
			action[0]: (action[2], action[3]) for action in view._get_actions()
		}
		self.assertEqual(('', TOGGLE_COMMAND), actions['Hide line numbers'])
		# Mac hints show key symbols (⌃G) instead of the binding text:
		self.assertEqual(
			(format_shortcut_hint(['Ctrl+G']), GO_TO_LINE_COMMAND),
			actions['Go to line…']
		)
		commands = view._bindable_commands()
		self.assertIn(TOGGLE_COMMAND, commands)
		self.assertIn(GO_TO_LINE_COMMAND, commands)

	def test_listed_in_view_and_edit_mode(self):
		view = self._open()
		# The viewer registry is empty here; navigation entries are not under test.
		patcher = patch.object(view._nav, 'actions', return_value=[])
		patcher.start()
		self.addCleanup(patcher.stop)
		self._assert_listed(view)
		view._enter_edit_mode()
		self._assert_listed(view)
