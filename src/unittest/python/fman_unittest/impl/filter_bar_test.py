"""
The live filter box: its size under font zoom, and the wait for a pause in
typing before it filters.

The box is a free child of the pane, outside any layout, so Qt sizes it once on
its first show. Without `FilterBar.event()` reacting to the layout request the
zoomed font sends, the text grows but the box keeps its old width.

Deliberately named `*_test.py` rather than `test_*.py`, so `python build.py
test` does not discover it: it needs a QApplication of its own, and stray Qt
state is what makes that suite hang (see CLAUDE.md). Run it via
tools\\run_view_tests.bat.
"""

from fman.impl.model import SortedFileSystemModel
from fman.impl.controller import Controller
from fman.impl.widgets import DirectoryPaneWidget, FilterBar
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QKeyEvent, QStandardItem, QStandardItemModel
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QTableView, QWidget
from unittest import TestCase
from unittest.mock import MagicMock, patch

# Mirrors the FilterBar rules in styles.qss and the font zoom rule of Theme.
BASE_SHEET = 'FilterBar { min-width: 8em; } ' \
	'FilterBar QLineEdit { font-size: 9pt; width: 7em; margin: 0 .25em; }'
ZOOMED_SHEET = BASE_SHEET + ' FilterBar QLineEdit { font-size: 13pt; }'
PADDING = 5

# Long enough that no test sees the wait end on its own.
LONG_DELAY_MS = 60000

class FilterBarZoomTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])
	def setUp(self):
		super().setUp()
		self._sheet_before = self.app.styleSheet()
		self.addCleanup(self.app.setStyleSheet, self._sheet_before)
		self._parent = QWidget()
		self.addCleanup(self._parent.deleteLater)
		self._parent.resize(600, 400)
		self._parent.show()
		self._file_view = QTableView(self._parent)
		model = MagicMock(spec=SortedFileSystemModel)
		self._bar = FilterBar(self._parent, model, self._file_view)
		self._set_sheet(BASE_SHEET)
	def test_box_widens_when_zoomed_while_open(self):
		self._open()
		width_before = self._bar.width()
		self._set_sheet(ZOOMED_SHEET)
		self.assertGreater(self._bar.width(), width_before)
		self.assertEqual(self._bar.sizeHint().width(), self._bar.width())
	def test_box_shrinks_back_after_reset_while_hidden(self):
		self._open()
		base_width = self._bar.width()
		self._set_sheet(ZOOMED_SHEET)
		self._bar.hide()
		self._set_sheet(BASE_SHEET)
		self._open()
		self.assertEqual(base_width, self._bar.width())
	def test_box_stays_in_bottom_right_corner_after_zoom(self):
		self._open()
		self._set_sheet(ZOOMED_SHEET)
		scroll_bar = self._file_view.verticalScrollBar()
		right = self._parent.width() - PADDING
		if scroll_bar.isVisible():
			right -= scroll_bar.width()
		geometry = self._bar.geometry()
		self.assertEqual(right, geometry.right() + 1)
		self.assertEqual(
			self._parent.height() - PADDING, geometry.bottom() + 1
		)
	def _open(self):
		self._bar.show()
		self._bar.reposition()
		self.app.processEvents()
	def _set_sheet(self, sheet):
		self.app.setStyleSheet(sheet)
		self.app.processEvents()

class LiveFilterDelayTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])
	def setUp(self):
		super().setUp()
		self._parent = QWidget()
		self.addCleanup(self._parent.deleteLater)
		self._parent.resize(600, 400)
		self._parent.show()
		self._model = _Rows(['alpha', 'beta', 'x-beta'])
		self._view = QTableView(self._parent)
		self._view.setModel(self._model)
		self._bar = FilterBar(self._parent, self._model, self._view)
		self._view.setCurrentIndex(self._model.index(0, 0))
		self._controller = MagicMock(spec=Controller)
		self._controller.is_shortcut.return_value = False
		self._controller.handle_shortcut.return_value = False
		self._controller.handle_nonexistent_shortcut.return_value = False
		self._pane = DirectoryPaneWidget.__new__(DirectoryPaneWidget)
		QWidget.__init__(self._pane)
		self.addCleanup(self._pane.deleteLater)
		self._pane._filter_bar = self._bar
		self._pane._controller = self._controller
		self._set_delay(LONG_DELAY_MS)
	def test_quick_letters_update_the_model_once(self):
		self._set_delay(100)
		self._type('bet')
		self.assertEqual(0, self._model.updates)
		self.assertTrue(self._bar.isVisible())
		self._wait_for_update()
		self.assertEqual(1, self._model.updates)
		self.assertEqual(['beta', 'x-beta'], self._model.names())
		self.assertEqual('beta', self._view.currentIndex().data())
	def test_flush_applies_a_waiting_filter_once(self):
		self._type('b')
		self._bar.flush()
		self._bar.flush()
		self.assertEqual(1, self._model.updates)
		self.assertEqual('beta', self._view.currentIndex().data())
	def test_flush_without_a_waiting_filter_does_nothing(self):
		self._bar.flush()
		self.assertEqual(0, self._model.updates)
	def test_close_clears_at_once_and_ends_the_wait(self):
		self._type('b')
		self._bar.close()
		self.assertEqual(['alpha', 'beta', 'x-beta'], self._model.names())
		self.assertEqual(1, self._model.updates)
		self._bar.flush()
		self.assertEqual(1, self._model.updates)
	def test_close_leaves_the_cursor_alone(self):
		self._type('b')
		self._bar.flush()
		self._view.setCurrentIndex(self._model.index(1, 0))
		with patch.object(self._bar, '_select_row_with_prefix') as select:
			self._bar.close()
		select.assert_not_called()
	def test_backspace_to_empty_applies_at_once(self):
		self._type('b')
		self._bar.flush()
		self._press(Qt.Key_Backspace, '\b')
		self.assertEqual(['alpha', 'beta', 'x-beta'], self._model.names())
		self.assertFalse(self._bar.isVisible())
	def test_zero_delay_applies_every_letter_at_once(self):
		self._set_delay(0)
		self._type('be')
		self.assertEqual(2, self._model.updates)
		self.assertEqual('beta', self._view.currentIndex().data())
	def test_acting_keys_filter_before_the_shortcut_runs(self):
		ctrl, alt, meta = \
			Qt.ControlModifier, Qt.AltModifier, Qt.MetaModifier
		for key, text, modifiers in (
			(Qt.Key_Return, '\r', Qt.NoModifier),
			(Qt.Key_Delete, '\x7f', Qt.NoModifier),
			(Qt.Key_Down, '', Qt.NoModifier),
			(Qt.Key_Space, ' ', Qt.NoModifier),
			(Qt.Key_F5, '', Qt.NoModifier),
			(Qt.Key_C, '\x03', ctrl), (Qt.Key_C, 'c', alt),
			(Qt.Key_C, 'c', meta)
		):
			with self.subTest(key=key, modifiers=int(modifiers)):
				self._bar.close()
				self._view.setCurrentIndex(self._model.index(0, 0))
				self._type('b')
				self.assertEqual('beta', self._cursor_seen_by(
					key, text, modifiers))
	def test_letter_bound_to_a_shortcut_filters_first(self):
		self._type('b')
		self._controller.is_shortcut.return_value = True
		self.assertEqual('beta', self._cursor_seen_by(Qt.Key_X, 'x'))
	def test_plain_text_keeps_waiting(self):
		self._type('b')
		self._press(Qt.Key_E, 'E', Qt.ShiftModifier)
		self.assertEqual(0, self._model.updates)
	def _cursor_seen_by(self, key, text, modifiers=Qt.NoModifier):
		"""The file under the cursor when the key's shortcut runs."""
		seen = []
		def handle_shortcut(*_):
			seen.append(self._view.currentIndex().data())
			return True
		with patch.object(
			self._controller, 'handle_shortcut', side_effect=handle_shortcut
		):
			self._press(key, text, modifiers)
		return seen[0]
	def _type(self, text):
		for char in text:
			self._press(ord(char.upper()), char)
	def _press(self, key, text, modifiers=Qt.NoModifier):
		self._pane._on_key_pressed(
			QKeyEvent(QEvent.KeyPress, key, modifiers, text))
	def _set_delay(self, delay_ms):
		patcher = patch(
			'fman.impl.typing_delay.typing_delay_ms', return_value=delay_ms)
		patcher.start()
		self.addCleanup(patcher.stop)
	def _wait_for_update(self):
		for _ in range(500):
			if self._model.updates:
				return
			QTest.qWait(10)
		self.fail('The filter was not applied within 5 seconds.')

class _Rows(QStandardItemModel):
	"""Stands in for the sorted model and its source model in one."""
	def __init__(self, names):
		super().__init__()
		self.updates = 0
		self._all_names = names
		self._show(names)
	def add_filter(self, filter_):
		self._filter = filter_
	def sourceModel(self):
		return self
	def update(self):
		self.updates += 1
		self._show([
			name for name in self._all_names if self._filter('file:///' + name)
		])
	def names(self):
		return [self.index(i, 0).data() for i in range(self.rowCount())]
	def _show(self, names):
		self.setRowCount(0)
		for name in names:
			self.appendRow(QStandardItem(name))
