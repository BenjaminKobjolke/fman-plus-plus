"""Tests for a Quicksearch shown as a tool window next to the panes."""

from pathlib import Path
from string import Template
from threading import Thread
from unittest import TestCase

from PyQt5 import sip
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QFontMetrics
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLineEdit, QPushButton

from fman import QuicksearchItem
from fman.impl.in_window_dialog import Scrim
from fman.impl.quicksearch_window import QuicksearchWindow
from fman.impl.themes import DEFAULT_TOKENS
from fman.impl.widgets import MainWindow
from fman_unittest.impl.quicksearch_test import _CSS, _bundled_font

_TITLE = 'Everything'
_RESOURCES = Path(__file__).parents[4] / 'main' / 'resources'


def _windows_style_sheet():
	qss = ''.join(
		(_RESOURCES / name).read_text(encoding='utf-8')
		for name in ('base/styles.qss', 'windows/os_styles.qss')
	)
	return Template(qss).safe_substitute(DEFAULT_TOKENS)


class QuicksearchWindowTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.items = [QuicksearchItem('hit')]
		self.window = MainWindow(self.app, [], _Theme(), None, None, None)
		self.window.resize(900, 600)
		self.pane = QLineEdit()
		self.window.setCentralWidget(self.pane)
		# Stands in for the DirectoryPaneWidgets, which need a file system.
		self.pane.focus = self.pane.setFocus
		self.window._panes = [self.pane]
		self.window.show()
		self.window.activateWindow()
		self.app.processEvents()
		self.calls = []

	def tearDown(self):
		for search in self._open_windows():
			search.reject()
		for call in self.calls:
			self._wait_for(lambda: not call.thread.is_alive())
		self.window.close()
		self.window.deleteLater()
		self.app.processEvents()

	def test_stays_open_without_dimming_when_a_pane_is_clicked(self):
		call, search = self._open()
		self.assertTrue(search.isWindow())
		self.assertFalse(search.isModal())
		self.assertIsNone(self.window.findChild(Scrim))
		self._activate_main_window()
		QTest.mouseClick(self.pane, Qt.LeftButton)
		self.app.processEvents()
		self.assertTrue(search.isVisible())
		self.assertTrue(call.thread.is_alive())

	def test_tab_goes_to_the_pane_and_back(self):
		_, search = self._open()
		self.assertIs(search._query, QApplication.focusWidget())
		QTest.keyClick(search._query, Qt.Key_Tab)
		self.app.processEvents()
		self.assertIs(self.pane, QApplication.focusWidget())
		self.assertTrue(search.isVisible())
		self.assertTrue(self.window.focus_next_tool_window())
		self.app.processEvents()
		self.assertIs(search._query, QApplication.focusWidget())

	def test_tab_visits_every_open_tool_window_before_the_pane(self):
		_, first = self._open('First')
		_, second = self._open('Second')
		self.window.focus_next_tool_window()
		self.app.processEvents()
		self.assertIs(first, QApplication.activeWindow())
		QTest.keyClick(first._query, Qt.Key_Tab)
		self.app.processEvents()
		self.assertIs(second, QApplication.activeWindow())
		QTest.keyClick(second._query, Qt.Key_Tab)
		self.app.processEvents()
		self.assertIs(self.pane, QApplication.focusWidget())

	def test_shift_tab_reaches_the_minimize_button(self):
		_, search = self._open()
		QTest.keyClick(search._query, Qt.Key_Tab, Qt.ShiftModifier)
		self.assertIs(self._minimize_button(search), QApplication.focusWidget())

	def test_minimize_button_is_a_square_inside_the_title_row(self):
		_, search = self._open()
		for width in (search.width(), search.width() + 100):
			search._resize_to(width)
			self.app.processEvents()
			button = self._minimize_button(search).geometry()
			self.assertEqual(button.width(), button.height())
			self.assertTrue(search._header.geometry().contains(button))

	def test_minimize_button_draws_the_whole_dash(self):
		self.window.setFont(_bundled_font())
		self.window.setStyleSheet(_windows_style_sheet())
		_, search = self._open()
		button = self._minimize_button(search)
		image = button.grab().toImage()
		# Without the transparent border.
		columns = [
			x for x in range(2, image.width() - 2)
			if any(
				image.pixelColor(x, y) != image.pixelColor(2, 2)
				for y in range(2, image.height() - 2)
			)
		]
		dash = QFontMetrics(button.font()).boundingRect(button.text()).width()
		self.assertGreaterEqual(len(columns), dash - 1)

	def test_no_tool_window_to_focus(self):
		self.assertFalse(self.window.focus_next_tool_window())

	def test_minimize_and_restore_keep_the_search(self):
		call, search = self._open()
		QTest.keyClicks(search._query, 'abc')
		self._minimize_button(search).click()
		self._activate_main_window()
		self.assertFalse(search.isVisible())
		self.assertTrue(call.thread.is_alive())
		tool_windows = self.window.get_tool_windows()
		self.assertEqual([(search, _TITLE)], tool_windows.minimized())
		self.assertFalse(self.window.focus_next_tool_window())
		tool_windows.restore(search)
		self.app.processEvents()
		self.assertTrue(search.isVisible())
		self.assertEqual('abc', search._query.text())
		self.assertIs(search._query, QApplication.focusWidget())

	def test_ctrl_m_minimizes_and_keeps_the_query(self):
		call, search = self._open()
		QTest.keyClicks(search._query, 'abc')
		QTest.keyClick(search._query, Qt.Key_M, Qt.ControlModifier)
		self.assertEqual(
			[(search, _TITLE)], self.window.get_tool_windows().minimized())
		self.assertEqual('abc', search._query.text())
		self.assertTrue(call.thread.is_alive())

	def test_hits_that_arrive_while_minimized_show_after_restore(self):
		call, search = self._open()
		search.minimize()
		self.items = [QuicksearchItem('late hit')]
		call.refresh()
		self.app.processEvents()
		self.window.get_tool_windows().restore(search)
		self.assertEqual(['late hit'], [i.value for i in search._curr_items])

	def test_enter_returns_the_hit_and_deletes_the_window(self):
		call, search = self._open(query='abc')
		QTest.keyClick(search._query, Qt.Key_Return)
		self.assertEqual(('abc', 'hit', False), self._result(call))
		QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
		self.assertTrue(sip.isdeleted(search))
		self.assertIsNone(
			self.window.get_tool_windows().visible_minimizable())

	def test_shift_enter_returns_the_alternate_accept(self):
		call, search = self._open(query='abc')
		QTest.keyClick(search._query, Qt.Key_Return, Qt.ShiftModifier)
		self.assertEqual(('abc', 'hit', True), self._result(call))

	def test_escape_and_window_button_cancel(self):
		call, search = self._open()
		QTest.keyClick(search._query, Qt.Key_Escape)
		self.assertIsNone(self._result(call))
		call, search = self._open()
		search.close()
		self.assertIsNone(self._result(call))

	def test_same_title_brings_the_open_window_back(self):
		call, search = self._open()
		search.minimize()
		self._activate_main_window()
		second = self._call()
		self.assertIsNone(self._result(second))
		self.app.processEvents()
		self.assertEqual([search], self._open_windows())
		self.assertTrue(search.isVisible())
		self.assertIs(search, QApplication.activeWindow())
		self.assertEqual([], self.window.get_tool_windows().minimized())
		self.assertTrue(call.thread.is_alive())

	def test_long_title_does_not_widen_the_window(self):
		_, short = self._open('Short')
		_, long = self._open('C:/' + 'very_long_folder/' * 40)
		self.assertEqual(short.width(), long.width())

	def test_opens_over_the_main_window(self):
		self.window.move(200, 100)
		_, search = self._open()
		self.assertTrue(
			self.window.geometry().contains(search.geometry().center()))

	def test_refuses_to_block_the_main_thread(self):
		with self.assertRaises(RuntimeError):
			self.window.show_quicksearch_window(lambda _query: [], _TITLE)

	def _open(self, title=_TITLE, query=''):
		before = self._open_windows()
		call = self._call(title, query)
		self._wait_for(lambda: len(self._open_windows()) > len(before))
		search, = [w for w in self._open_windows() if w not in before]
		self.app.processEvents()
		return call, search

	def _call(self, title=_TITLE, query=''):
		call = _Call(
			self.window, lambda _query: self.items, title, query)
		self.calls.append(call)
		call.thread.start()
		return call

	def _result(self, call):
		self._wait_for(lambda: not call.thread.is_alive())
		return call.result

	def _open_windows(self):
		return [
			w for w in self.window.findChildren(QuicksearchWindow)
			if not w.closed.is_set()
		]

	def _activate_main_window(self):
		# Windows does this when a tool window hides; offscreen Qt does not.
		self.window.activateWindow()
		self.app.processEvents()

	def _minimize_button(self, search):
		return search.findChild(QPushButton, 'tool-window-minimize')

	def _wait_for(self, condition):
		for _ in range(400):
			if condition():
				return
			QTest.qWait(5)
		self.fail('Timed out')


class _Call:
	"""Runs show_quicksearch_window on a thread, as fman runs commands."""
	def __init__(self, window, get_items, title, query):
		self.result = 'not set'
		self.refresh = None
		def run():
			self.result = window.show_quicksearch_window(
				get_items, title, query=query, alt_accept=True,
				set_refresh=lambda refresh: setattr(self, 'refresh', refresh)
			)
		self.thread = Thread(target=run, daemon=True)


class _Theme:
	def get_quicksearch_item_css(self):
		return _CSS
