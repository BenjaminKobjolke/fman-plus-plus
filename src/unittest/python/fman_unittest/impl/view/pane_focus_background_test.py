"""Run via tools\\run_view_tests.bat; this suite owns a QApplication."""

from fman.impl.themes import DEFAULT_FONT, build_tokens, resolve_colors, \
	substitute
from fman.impl.view import FileListView
from fman.impl.view.active_pane_marker import ACTIVE_PROPERTY, ActivePaneMarker
from fman.impl.view.backgrounds import TRANSPARENT_PROPERTY
from fman.impl.view.compact_view import CompactFileView
from fman_unittest.impl.test_themes import _RESOURCES
from fman_unittest.impl.view.compact_view_test import StubPaneModel
from os.path import join
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QColor, QImage
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QWidget
from unittest import TestCase

_ACTIVE = '#000080'
_INACTIVE = '#800000'


class _PaneModel(StubPaneModel):
	def set_num_rows_to_preload(self, _num_rows):
		pass


class PaneFocusBackgroundTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		with open(join(_RESOURCES, 'base', 'styles.qss'), encoding='utf-8') as f:
			styles = f.read()
		colors = resolve_colors({'colors': {
			'pane_active_bg': _ACTIVE, 'pane_inactive_bg': _INACTIVE
		}})
		self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
		self.app.setStyleSheet(
			substitute(styles, build_tokens(colors, DEFAULT_FONT))
		)
		self.model = _PaneModel(['a', 'b', 'c', 'd', 'e'])
		self.window = QWidget()
		self.window.setLayout(QHBoxLayout())
		self.window.resize(400, 200)
		self.addCleanup(self.window.deleteLater)

	def test_file_list_focus_swaps_the_backgrounds(self):
		left, right = self._add(
			FileListView(None, lambda *_: []), FileListView(None, lambda *_: [])
		)
		self._assert_swaps(left, right)

	def test_compact_view_focus_swaps_the_backgrounds(self):
		file_view = FileListView(None, lambda *_: [])
		file_view.setModel(self.model)
		self.addCleanup(file_view.deleteLater)
		left, right = self._add(
			CompactFileView(file_view), CompactFileView(file_view)
		)
		self._assert_swaps(left, right)

	def test_glass_paints_the_pane_see_through(self):
		view = FileListView(None, lambda *_: [])
		self.addCleanup(view.deleteLater)
		self._add(view)
		view.set_backgrounds((), 0, 0.5)
		self.assertTrue(view.property(TRANSPARENT_PROPERTY))
		viewport = view.viewport()
		image = QImage(viewport.size(), QImage.Format_ARGB32)
		image.fill(Qt.transparent)
		viewport.render(image)
		corner = image.pixelColor(viewport.width() - 2, viewport.height() - 2)
		self.assertAlmostEqual(0.5, corner.alphaF(), delta=0.01)

	def test_marker_flags_widgets_while_focus_is_inside_the_pane(self):
		pane = QWidget()
		self.addCleanup(pane.deleteLater)
		pane.setLayout(QHBoxLayout())
		child = QLineEdit()
		pane.layout().addWidget(child)
		marked = (QWidget(pane), QWidget(pane))
		marker = ActivePaneMarker(pane, marked)
		elsewhere = QWidget()
		self.addCleanup(elsewhere.deleteLater)

		marker._on_focus_changed(None, child)
		self.assertEqual([True, True], [w.property(ACTIVE_PROPERTY) for w in marked])

		marker._on_focus_changed(child, elsewhere)
		self.assertEqual([False, False], [w.property(ACTIVE_PROPERTY) for w in marked])

	def _add(self, *views):
		for view in views:
			view.setModel(self.model)
			self.window.layout().addWidget(view)
		self.window.show()
		self.window.activateWindow()
		return views

	def _assert_swaps(self, left, right):
		self._focus(left)
		self._assert_background(left, _ACTIVE)
		self._assert_background(right, _INACTIVE)
		self._focus(right)
		self._assert_background(left, _INACTIVE)
		self._assert_background(right, _ACTIVE)

	def _focus(self, view):
		view.setFocus()
		self.app.processEvents()

	def _assert_background(self, view, expected):
		image = self.window.grab().toImage()
		# Rows 2 and 3: the focused view puts its cursor on row 0, and two
		# neighbours cover a plain and a striped row.
		for row in (2, 3):
			rect = view.visualRect(self.model.index(row, 0))
			# The right edge of the cell, clear of the name's glyphs.
			point = view.viewport().mapTo(
				self.window, QPoint(rect.right() - 2, rect.center().y())
			)
			self.assertEqual(
				QColor(expected).name(), image.pixelColor(point).name(),
				'row %d of %s' % (row, type(view).__name__)
			)
