"""Pane tab bar tests use a QApplication of their own."""

from fman.impl.pane_tabs import PaneTabs, TabState
from fman.impl.view.pane_tab_bar import PaneTabBar, _fit_widths, install_tab_bar
from PyQt5.QtCore import QEvent, QPointF, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from unittest import TestCase


class PaneTabBarTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.bar = PaneTabBar()
		self.addCleanup(self.bar.deleteLater)
		self.tabs = PaneTabs(TabState('file://C:/Users'))

	def test_hidden_with_one_tab(self):
		self.bar.sync(self.tabs)

		self.assertTrue(self.bar.isHidden())

	def test_visible_with_two_tabs(self):
		self.tabs.open_after_active(TabState('file://C:/Temp'))

		self.bar.sync(self.tabs)

		self.assertFalse(self.bar.isHidden())

	def test_titles_elide_at_the_end(self):
		self.assertEqual(Qt.ElideRight, self.bar.elideMode())
		self.assertFalse(self.bar.usesScrollButtons())

	def test_tabs_shrink_to_a_narrow_bar(self):
		self.tabs = PaneTabs(TabState('file://C:/some-long-folder-name'))
		self.tabs.open_after_active(TabState('file://C:/another-long-folder-name'))
		self.bar.sync(self.tabs)
		self.bar.resize(150, self.bar.sizeHint().height())
		self.bar.show()
		self.app.processEvents()

		self.assertLessEqual(self.bar.tabRect(1).right(), self.bar.width())

	def test_narrow_bar_keeps_short_tab_whole(self):
		self.tabs = PaneTabs(TabState('file://C:/a'))
		self.tabs.open_after_active(TabState('file://C:/' + 'long-folder-name' * 5))
		self.bar.sync(self.tabs)
		self.bar.resize(200, self.bar.sizeHint().height())
		self.bar.show()
		self.app.processEvents()

		self.assertGreaterEqual(
			self.bar.tabRect(0).width(),
			self.bar.fontMetrics().horizontalAdvance(self.bar.tabText(0))
		)
		# The long tab gets the space the short one does not need.
		self.assertGreater(self.bar.tabRect(1).width(), self.bar.width() // 2)
		self.assertLessEqual(self.bar.tabRect(1).right(), self.bar.width())

	def test_fit_widths_shrinks_only_the_widest(self):
		self.assertEqual([30, 85, 85], _fit_widths([30, 100, 200], 200))
		self.assertEqual([30, 60], _fit_widths([30, 60], 200))
		self.assertEqual([50, 50], _fit_widths([80, 90], 100))

	def test_wide_bar_gives_tab_its_full_title(self):
		self.tabs = PaneTabs(TabState('file://C:/some-long-folder-name'))
		self.tabs.open_after_active(TabState('file://C:/another-long-folder-name'))
		self.bar.sync(self.tabs)
		self.bar.resize(1000, self.bar.sizeHint().height())
		self.bar.show()
		self.app.processEvents()

		for index in range(self.bar.count()):
			with self.subTest(index=index):
				self.assertGreaterEqual(
					self.bar.tabRect(index).width(),
					self.bar.fontMetrics().horizontalAdvance(self.bar.tabText(index))
				)

	def test_labels_tooltips_and_current_index_follow_sync(self):
		self.tabs.open_after_active(TabState('file://C:/Temp'))
		self.tabs.open_after_active(TabState('drives://'))
		self.tabs.activate(1)

		self.bar.sync(self.tabs)

		self.assertEqual(
			['Users', 'Temp', 'drives://'],
			[self.bar.tabText(i) for i in range(self.bar.count())]
		)
		self.assertEqual('C:/Temp', self._path(1))
		self.assertEqual(1, self.bar.currentIndex())
	def test_custom_tab_name_overrides_folder_label(self):
		self.tabs = PaneTabs(TabState('file://C:/Users', name='Work'))
		self.tabs.open_after_active(TabState('file://C:/Temp'))
		self.bar.sync(self.tabs)
		self.assertEqual('Work', self.bar.tabText(0))
		self.assertEqual('Temp', self.bar.tabText(1))

	def test_sync_drops_tabs_that_were_closed(self):
		self.tabs.open_after_active(TabState('file://C:/Temp'))
		self.bar.sync(self.tabs)
		self.tabs.close(1)

		self.bar.sync(self.tabs)

		self.assertEqual(1, self.bar.count())
		self.assertTrue(self.bar.isHidden())

	def test_middle_click_requests_close(self):
		closes = self._show_two_tabs_and_record('tab_close_requested')

		self._click(1, Qt.MiddleButton)

		self.assertEqual([1], closes)

	def test_left_click_reports_tab_without_switching(self):
		clicks = self._show_two_tabs_and_record('tab_clicked')

		self._click(0, Qt.LeftButton)

		self.assertEqual([0], clicks)
		# The command switches tabs; the bar only follows the model.
		self.assertEqual(1, self.bar.currentIndex())
	def test_double_click_reports_tab(self):
		clicks = self._show_two_tabs_and_record('tab_double_clicked')
		pos = QPointF(self.bar.tabRect(0).center())
		QApplication.sendEvent(self.bar, QMouseEvent(
			QEvent.MouseButtonDblClick, pos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier
		))
		self.assertEqual([0], clicks)

	def test_install_tab_bar_puts_bar_above_pane_content(self):
		pane = QWidget()
		self.addCleanup(pane.deleteLater)
		pane.setLayout(QVBoxLayout())
		pane.layout().addWidget(QLabel('location bar'))

		bar = install_tab_bar(pane, _RecordingController())

		self.assertIs(bar, pane.layout().itemAt(0).widget())
		self.assertTrue(bar.isHidden())

	def test_install_tab_bar_forwards_clicks_to_the_controller(self):
		pane = QWidget()
		self.addCleanup(pane.deleteLater)
		pane.setLayout(QVBoxLayout())
		controller = _RecordingController()
		bar = install_tab_bar(pane, controller)

		bar.tab_clicked.emit(1)
		bar.tab_close_requested.emit(0)
		bar.tab_double_clicked.emit(1)

		self.assertEqual(
			[('on_tab_clicked', pane, 1), ('on_tab_close_requested', pane, 0),
			 ('on_tab_double_clicked', pane, 1)],
			controller.calls
		)

	def _show_two_tabs_and_record(self, signal_name):
		self.tabs.open_after_active(TabState('file://C:/Temp'))
		self.bar.sync(self.tabs)
		self.bar.show()
		self.app.processEvents()
		result = []
		getattr(self.bar, signal_name).connect(result.append)
		return result

	def _path(self, index):
		return self.bar.tabToolTip(index).replace('\\', '/')

	def _click(self, index, button):
		pos = QPointF(self.bar.tabRect(index).center())
		for event_type in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
			QApplication.sendEvent(self.bar, QMouseEvent(
				event_type, pos, button, button, Qt.NoModifier
			))


class _RecordingController:
	def __init__(self):
		self.calls = []

	def on_tab_clicked(self, pane_widget, index):
		self.calls.append(('on_tab_clicked', pane_widget, index))

	def on_tab_close_requested(self, pane_widget, index):
		self.calls.append(('on_tab_close_requested', pane_widget, index))
	def on_tab_double_clicked(self, pane_widget, index):
		self.calls.append(('on_tab_double_clicked', pane_widget, index))
