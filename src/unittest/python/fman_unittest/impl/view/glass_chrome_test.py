"""Run via tools\\run_view_tests.bat; this suite owns a QApplication."""

from fman.impl.background import Background, DEFAULT_ANCHOR, DEFAULT_FIT
from fman.impl.themes import DEFAULT_FONT, build_tokens, resolve_colors, \
	substitute
from fman.impl.view.backgrounds import GLASS_PROPERTY, \
	TRANSPARENT_PROPERTY, apply_chrome, glass_free_region, paint_tab_bar_gaps
from fman.impl.view.location_bar import LocationBar
from fman.impl.view.pane_tab_bar import PaneTabBar
from fman_unittest.impl.test_themes import _RESOURCES
from os.path import join
from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QColor, QImage, QPainter, QStandardItemModel
from PyQt5.QtWidgets import QApplication, QHeaderView, QStatusBar, QWidget
from unittest import TestCase


class GlassChromeTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		with open(join(_RESOURCES, 'base', 'styles.qss'), encoding='utf-8') as f:
			styles = f.read()
		colors = resolve_colors({})
		self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
		self.app.setStyleSheet(
			substitute(styles, build_tokens(colors, DEFAULT_FONT, 0.5))
		)

	def test_apply_chrome_selects_glass_and_transparent_flags(self):
		widget = QWidget()
		self.addCleanup(widget.deleteLater)

		apply_chrome(widget, (), 0.5)
		self.assertTrue(widget.property(GLASS_PROPERTY))
		self.assertFalse(widget.property(TRANSPARENT_PROPERTY))

		apply_chrome(widget, (_window_background(),), None)
		self.assertFalse(widget.property(GLASS_PROPERTY))
		self.assertTrue(widget.property(TRANSPARENT_PROPERTY))

		apply_chrome(widget, (), None)
		self.assertFalse(widget.property(GLASS_PROPERTY))
		self.assertFalse(widget.property(TRANSPARENT_PROPERTY))

	def test_glass_free_region_excludes_visible_flagged_children(self):
		window = QWidget()
		self.addCleanup(window.deleteLater)
		window.setGeometry(0, 0, 200, 120)
		visible = QWidget(window)
		visible.setGeometry(10, 10, 30, 20)
		visible.setProperty(GLASS_PROPERTY, True)
		hidden = QWidget(window)
		hidden.setGeometry(50, 10, 30, 20)
		hidden.setProperty(GLASS_PROPERTY, True)
		unflagged = QWidget(window)
		unflagged.setGeometry(90, 10, 30, 20)
		window.show()
		hidden.hide()
		self.app.processEvents()

		region = glass_free_region(window)
		self.assertFalse(region.contains(visible.geometry().center()))
		self.assertTrue(region.contains(hidden.geometry().center()))
		self.assertTrue(region.contains(unflagged.geometry().center()))
		self.assertTrue(region.contains(QRect(150, 70, 1, 1).center()))

	def test_tab_bar_gap_gets_header_glass_once(self):
		window = QWidget()
		self.addCleanup(window.deleteLater)
		window.resize(600, 60)
		tab_bar = PaneTabBar(window)
		tab_bar.addTab('First')
		tab_bar.addTab('Selected')
		tab_bar.setGeometry(0, 0, 600, 30)
		apply_chrome(tab_bar, (), 0.5)
		window.show()
		tab_bar.show()
		self.app.processEvents()
		image = QImage(window.size(), QImage.Format_ARGB32)
		image.fill(0)
		painter = QPainter(image)
		paint_tab_bar_gaps(painter, window)
		painter.end()
		self._assert_glass_pixel(image, 590, 5, resolve_colors({})['header_bg'])
		# Under the tabs the window paints nothing; the tabs bring their own tint.
		self.assertEqual(0, image.pixelColor(tab_bar.tabRect(0).center()).alpha())

	def test_glass_paints_theme_colors_at_half_alpha(self):
		colors = resolve_colors({})
		tab_bar = PaneTabBar()
		self.addCleanup(tab_bar.deleteLater)
		tab_bar.addTab('First')
		tab_bar.addTab('Selected')
		tab_bar.setCurrentIndex(1)
		tab_bar.resize(240, 40)
		apply_chrome(tab_bar, (), 0.5)
		tab_bar.show()
		self.app.processEvents()
		image = _render(tab_bar)
		self._assert_glass_pixel(image, tab_bar.tabRect(0).right() - 3, 5,
			colors['header_bg'])
		self._assert_glass_pixel(image, tab_bar.tabRect(1).right() - 3, 5,
			colors['pane_bg'])

		location_bar = LocationBar()
		self.addCleanup(location_bar.deleteLater)
		location_bar.resize(240, 30)
		apply_chrome(location_bar, (), 0.5)
		location_bar.show()
		self.app.processEvents()
		self._assert_glass_pixel(_render(location_bar), 230, 25,
			colors['input_bg'])

		header = QHeaderView(Qt.Horizontal)
		self.addCleanup(header.deleteLater)
		header.setModel(QStandardItemModel(1, 1))
		header.setSectionResizeMode(QHeaderView.Fixed)
		header.setDefaultSectionSize(180)
		header.resize(200, 30)
		apply_chrome(header, (), 0.5)
		header.show()
		self.app.processEvents()
		self._assert_glass_pixel(_render(header), 150, 1,
			colors['header_bg'])

		status_bar = QStatusBar()
		self.addCleanup(status_bar.deleteLater)
		status_bar.setSizeGripEnabled(False)
		status_bar.resize(240, 30)
		apply_chrome(status_bar, (), 0.5)
		status_bar.show()
		self.app.processEvents()
		self._assert_glass_pixel(_render(status_bar), 230, 5,
			colors['statusbar_bg_top'])

	def _assert_glass_pixel(self, image, x, y, theme_color):
		pixel = image.pixelColor(x, y)
		self.assertAlmostEqual(128, pixel.alpha(), delta=2)
		expected = QColor(theme_color)
		for actual, component in zip(
			(pixel.red(), pixel.green(), pixel.blue()),
			(expected.red(), expected.green(), expected.blue())
		):
			self.assertAlmostEqual(component, actual, delta=1)


def _window_background():
	return Background('window.png', 'window', DEFAULT_FIT, DEFAULT_ANCHOR, 1.0)


def _render(widget):
	image = QImage(widget.size(), QImage.Format_ARGB32)
	image.fill(0)
	widget.render(image)
	return image
