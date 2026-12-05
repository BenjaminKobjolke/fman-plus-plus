"""Run via tools\\run_view_tests.bat; this suite owns a QApplication."""

from fman.impl.view import FileListView
from fman.impl.view.pane_view_mode import PaneViewMode
from fman.impl.view.thumbnail_settings import ThumbnailSettings
from fman_unittest.impl.view.compact_view_test import StubPaneModel
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QSize
from unittest.mock import Mock
from PyQt5.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
from unittest import TestCase


class PaneViewModeTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.pane = QWidget()
		self.layout = QVBoxLayout(self.pane)
		self.file_view = FileListView(self.pane, lambda *_: [])
		self.pane._location_bar = QLineEdit(self.pane)
		self.model = StubPaneModel(['alpha', 'beta'])
		self.file_view.setModel(self.model)
		self.layout.addWidget(self.file_view)
		self.pane.setFocusProxy(self.file_view)
		self.mode = PaneViewMode(self.pane, self.file_view)
		self.addCleanup(self.pane.deleteLater)

	def test_set_compact_swaps_visible_view_and_focus_proxy(self):
		self.mode.set_compact(True)
		compact_view = self.mode.visible_view()
		self.assertIsNot(compact_view, self.file_view)
		self.assertFalse(compact_view.isHidden())
		self.assertTrue(self.file_view.isHidden())
		self.assertIs(self.pane.focusProxy(), compact_view)
		self.assertIs(self.pane._location_bar.focusProxy(), compact_view)

		self.mode.set_compact(False)
		self.assertTrue(compact_view.isHidden())
		self.assertIs(self.pane.focusProxy(), self.file_view)
		self.assertIs(self.pane._location_bar.focusProxy(), self.file_view)

	def test_switching_view_modes_keeps_them_exclusive_and_disposes_old_view(self):
		self.mode.set_thumbnails(True)
		thumbnail_view = self.mode.visible_view()
		self.assertTrue(self.mode.is_thumbnails())
		self.assertFalse(self.mode.is_compact())
		self.assertFalse(thumbnail_view.isHidden())
		self.assertTrue(self.file_view.isHidden())
		self.assertIs(self.pane.focusProxy(), thumbnail_view)
		self.assertIs(self.pane._location_bar.focusProxy(), thumbnail_view)

		self.mode.set_compact(True)
		compact_view = self.mode.visible_view()
		self.assertTrue(self.mode.is_compact())
		self.assertFalse(self.mode.is_thumbnails())
		self.assertFalse(compact_view.isHidden())
		self.assertTrue(thumbnail_view.isHidden())
		self.assertIs(self.pane.focusProxy(), compact_view)
		QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
		self.assertTrue(sip.isdeleted(thumbnail_view))

		self.mode.set_compact(False)
		self.assertFalse(self.mode.is_compact())
		self.assertFalse(self.mode.is_thumbnails())
		self.assertIs(self.mode.visible_view(), self.file_view)
		self.assertFalse(self.file_view.isHidden())
		self.assertIs(self.pane.focusProxy(), self.file_view)
		QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
		self.assertTrue(sip.isdeleted(compact_view))

	def test_thumbnail_settings_apply_to_active_and_future_view(self):
		settings = ThumbnailSettings(size=256, image_extensions=('.png',))
		self.mode.set_thumbnail_settings(settings)
		self.mode.set_thumbnails(True)
		thumbnail_view = self.mode.visible_view()
		self.assertEqual(settings, thumbnail_view._thumbnail_cache._settings)
		self.assertEqual(QSize(256, 256), thumbnail_view.iconSize())

		self.mode.set_thumbnails(False)
		self.mode.set_thumbnails(True)
		self.assertEqual(settings, self.mode.visible_view()._thumbnail_cache._settings)

	def test_hide_and_restore_use_the_active_compact_view(self):
		self.mode.set_compact(True)
		compact_view = self.mode.visible_view()
		self.mode.hide()
		self.assertTrue(compact_view.isHidden())
		self.mode.restore()
		self.assertFalse(compact_view.isHidden())
		self.assertTrue(self.file_view.isHidden())

	def test_updates_reach_both_views_and_future_compact_view(self):
		self.mode.set_icon_size(24)
		self.mode.set_style_sheet('QWidget { color: red; }')
		self.mode.set_compact(True)
		compact_view = self.mode.visible_view()
		self.assertEqual(QSize(24, 24), compact_view.iconSize())
		self.assertIn('color: red', compact_view.styleSheet())
		self.assertEqual(QSize(24, 24), self.file_view.iconSize())
		self.assertIn('color: red', self.file_view.styleSheet())

	def test_double_click_is_forwarded_to_pane_callback(self):
		callback = Mock()
		mode = PaneViewMode(self.pane, self.file_view,
						on_doubleclicked=callback)
		mode.set_compact(True)
		index = self.model.index(0, 0)
		mode.visible_view().doubleClicked.emit(index)
		callback.assert_called_once_with(index)

	def test_miller_columns_mode_wraps_the_root_file_view(self):
		self.pane.create_miller_column = Mock()
		self.pane._on_miller_active_view_changed = Mock()
		self.pane._model = Mock()
		self.pane._model._fs.is_dir = Mock(return_value=False)
		self.mode.set_miller_columns(True)

		self.assertTrue(self.mode.is_miller_columns())
		self.assertIs(self.mode.active_file_view(), self.file_view)
		self.assertIs(self.mode.visible_view().active_view(), self.file_view)
		self.assertFalse(self.file_view.isHidden())

		self.mode.set_miller_columns(False)
		self.assertIs(self.mode.visible_view(), self.file_view)
