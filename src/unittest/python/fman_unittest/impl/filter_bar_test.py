"""
FilterBar size under font zoom: the live filter box widens with its text.

The box is a free child of the pane, outside any layout, so Qt sizes it once on
its first show. Without `FilterBar.event()` reacting to the layout request the
zoomed font sends, the text grows but the box keeps its old width.

Deliberately named `*_test.py` rather than `test_*.py`, so `python build.py
test` does not discover it: it needs a QApplication of its own, and stray Qt
state is what makes that suite hang (see CLAUDE.md). Run it via
tools\\run_view_tests.bat.
"""

from fman.impl.model import SortedFileSystemModel
from fman.impl.widgets import FilterBar
from PyQt5.QtWidgets import QApplication, QTableView, QWidget
from unittest import TestCase
from unittest.mock import MagicMock

# Mirrors the FilterBar rules in styles.qss and the font zoom rule of Theme.
BASE_SHEET = 'FilterBar { min-width: 8em; } ' \
	'FilterBar QLineEdit { font-size: 9pt; width: 7em; margin: 0 .25em; }'
ZOOMED_SHEET = BASE_SHEET + ' FilterBar QLineEdit { font-size: 13pt; }'
PADDING = 5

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
