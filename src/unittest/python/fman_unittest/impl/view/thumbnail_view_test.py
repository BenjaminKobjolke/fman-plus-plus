"""Run via tools\\run_view_tests.bat; this suite owns a QApplication."""

from fman.impl.view import FileListView
from fman.impl.view.thumbnail_settings import ThumbnailSettings
from fman.impl.view.thumbnail_view import ThumbnailFileView
from fman_unittest.impl.view.compact_view_test import StubPaneModel
from PyQt5.QtCore import Qt, QSize, QPoint
from PyQt5.QtGui import QColor, QImage, QKeyEvent, QPainter, QPixmap, QIcon
from PyQt5.QtWidgets import QApplication, QStyle
from PyQt5.QtCore import QRect
from unittest import TestCase
from unittest.mock import Mock


class ThumbnailViewTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.model = StubPaneModel(['one.png', 'two.png', 'three.png'])
		self.file_view = FileListView(None, lambda *_: [])
		self.file_view.setModel(self.model)
		self.file_view.request_rows = Mock()
		self.file_view.key_press_event_filter = Mock(return_value=True)
		self.cache = Mock()
		self.cache._settings = ThumbnailSettings()
		self.cache.get.return_value = None
		self.view = ThumbnailFileView(self.file_view, self.cache)
		self.view.resize(320, 240)
		self.view.setModel(self.model)
		self.view.setSelectionModel(self.file_view.selectionModel())
		self.view.set_thumbnail_settings(ThumbnailSettings(size=100))
		self.view.show()
		self.app.processEvents()
		self.addCleanup(self.view.deleteLater)
		self.addCleanup(self.file_view.deleteLater)

	def test_settings_set_icon_grid_and_wrapped_labels(self):
		self.assertEqual(self.view.viewMode(), self.view.IconMode)
		self.assertEqual(self.view.flow(), self.view.LeftToRight)
		self.assertTrue(self.view.isWrapping())
		self.assertEqual(self.view.verticalScrollBarPolicy(), Qt.ScrollBarAsNeeded)
		self.assertEqual(self.view.gridSize().width(), 124)
		self.assertEqual(
			self.view.gridSize().height(),
			100 + self.view.fontMetrics().height() * 2 + 12,
		)
		self.assertTrue(self.view.wordWrap())

	def test_model_and_selection_model_are_shared(self):
		self.assertIs(self.view.model(), self.file_view.model())
		self.assertIs(self.view.selectionModel(), self.file_view.selectionModel())
		self.file_view.select(['stub://two.png'])
		self.assertTrue(self.view.selectionModel().isSelected(self.model.index(1, 0)))

	def test_context_menu_is_forwarded_to_file_view(self):
		event = Mock()
		self.file_view.show_context_menu = Mock()
		index = self.model.index(0, 0)
		self.view._show_context_menu_for(event, index)
		args = self.file_view.show_context_menu.call_args.args
		self.assertIs(args[0], event)
		self.assertEqual(args[1], index)
		self.assertEqual(args[2], 0)

	def test_key_filter_is_shared(self):
		event = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_F5, Qt.NoModifier)
		self.view.keyPressEvent(event)
		self.file_view.key_press_event_filter.assert_called_once_with(event)

	def test_left_and_right_move_between_items_without_filtering(self):
		self.view.setCurrentIndex(self.model.index(0, 0))
		self.file_view.key_press_event_filter.reset_mock()

		right = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Right, Qt.NoModifier)
		self.view.keyPressEvent(right)
		self.assertEqual(self.view.currentIndex(), self.model.index(1, 0))

		left = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Left, Qt.NoModifier)
		self.view.keyPressEvent(left)
		self.assertEqual(self.view.currentIndex(), self.model.index(0, 0))
		self.file_view.key_press_event_filter.assert_not_called()

	def test_shift_right_selects_the_current_item(self):
		self.view.setCurrentIndex(self.model.index(0, 0))
		event = QKeyEvent(
			QKeyEvent.KeyPress, Qt.Key_Right, Qt.ShiftModifier
		)

		self.view.keyPressEvent(event)

		self.assertTrue(
			self.view.selectionModel().isSelected(self.model.index(0, 0))
		)

	def test_ctrl_left_reaches_key_filter(self):
		event = QKeyEvent(
			QKeyEvent.KeyPress, Qt.Key_Left, Qt.ControlModifier
		)

		self.view.keyPressEvent(event)

		self.file_view.key_press_event_filter.assert_called_once_with(event)

	def test_paint_requests_preview_urls_for_visible_rows(self):
		self.view._request_visible_rows()
		requested = self.cache.request.call_args.args[0]
		self.assertTrue(requested)
		self.assertTrue(all(url.startswith('stub://') for url in requested))

	def test_paint_requests_preview_for_item_centred_in_wide_cell(self):
		self.view.setModel(StubPaneModel(['a.jpg']))
		self.view.set_thumbnail_settings(ThumbnailSettings(size=128))
		self.view.resize(400, 300)
		self.app.processEvents()
		self.view.setGridSize(QSize(
			128 + self.view.GRID_PADDING,
			128 + self.view.fontMetrics().height() * 2 + 12,
		))
		self.cache.request.reset_mock()

		self.view._request_visible_rows()

		self.cache.request.assert_called_once_with(['stub://a.jpg'])

	def test_request_finds_rows_when_items_are_smaller_than_the_grid_cell(self):
		self.view.set_thumbnail_settings(ThumbnailSettings(size=200))
		self.view.resize(80, 100)
		self.app.processEvents()
		self.assertFalse(self.view.indexAt(QPoint(1, 1)).isValid())
		self.cache.request.reset_mock()
		self.file_view.request_rows.reset_mock()

		self.view._request_visible_rows()

		self.cache.request.assert_called_once_with(['stub://one.png'])
		self.file_view.request_rows.assert_called_once_with([0])

	def test_request_covers_rows_after_scrolling(self):
		model = StubPaneModel([f'{row}.png' for row in range(30)])
		self.view.setModel(model)
		self.file_view.setModel(model)
		self.view.setSelectionModel(self.file_view.selectionModel())
		self.view.scrollToBottom()
		self.app.processEvents()
		self.cache.request.reset_mock()
		self.file_view.request_rows.reset_mock()

		self.view._request_visible_rows()

		self.cache.request.assert_called_once()
		requested_urls = self.cache.request.call_args.args[0]
		self.assertIn('stub://29.png', requested_urls)
		self.assertNotIn('stub://0.png', requested_urls)

	def test_model_changes_keep_thumbnail_grid(self):
		self.view.setModel(StubPaneModel(['a.jpg']))
		self.view.set_thumbnail_settings(ThumbnailSettings(size=128))

		self.view.set_grid_width()

		self.assertEqual(
			self.view.gridSize(),
			QSize(
				128 + self.view.GRID_PADDING,
				128 + self.view.fontMetrics().height() * 2 + 12,
			),
		)

	def test_thumbnail_label_starts_below_reserved_preview_area(self):
		for icon_size, preview_size in ((16, 200), (48, 200), (128, 200), (128, 128)):
			with self.subTest(icon_size=icon_size, preview_size=preview_size):
				self._set_icon(QColor('green'), QSize(icon_size, icon_size))
				self._assert_label_below_preview(preview_size)

	def test_thumbnail_label_starts_below_preview_without_file_icon(self):
		self._assert_label_below_preview(200)

	def test_item_height_fits_preview_and_label(self):
		self.view.set_thumbnail_settings(ThumbnailSettings(size=200))
		height = self.view.itemDelegate().sizeHint(
			self._item_option(), self.model.index(0, 0)
		).height()
		self.assertGreaterEqual(height, 200 + self.view.fontMetrics().height())
		self.assertLessEqual(height, self.view.gridSize().height())

	def test_preview_hides_wide_file_icon(self):
		self._set_icon(QColor('green'), QSize(128, 128))
		preview = QPixmap(30, 30)
		preview.fill(QColor('red'))
		self.cache.get.return_value = preview
		image = self._paint_item()
		self.assertIn(QColor('red').rgba(), self._colors(image))
		self.assertNotIn(QColor('green').rgba(), self._colors(image))

	def test_file_icon_remains_visible_without_preview(self):
		self._set_icon(QColor('green'), QSize(64, 64))
		self.cache.get.return_value = None
		image = self._paint_item()
		self.assertIn(QColor('green').rgba(), self._colors(image))

	def _assert_label_below_preview(self, preview_size):
		self.view.set_thumbnail_settings(ThumbnailSettings(size=preview_size))
		option = self._item_option()
		self.view.itemDelegate().initStyleOption(option, self.model.index(0, 0))
		style = self.view.style()
		label = style.subElementRect(
			QStyle.SE_ItemViewItemText, option, self.view
		)
		preview = style.subElementRect(
			QStyle.SE_ItemViewItemDecoration, option, self.view
		)
		self.assertGreaterEqual(preview.height(), preview_size)
		self.assertGreater(label.top(), preview.bottom())

	def _item_option(self):
		# A bare QStyleOptionViewItem is disabled and puts the icon left of the
		# label, unlike the options the view paints with.
		option = self.view.viewOptions()
		option.rect = QRect(QPoint(0, 0), self.view.gridSize())
		return option

	def _set_icon(self, color, size):
		pixmap = QPixmap(size)
		pixmap.fill(color)
		self.model.setData(self.model.index(0, 0), QIcon(pixmap), Qt.DecorationRole)

	def _paint_item(self):
		option = self._item_option()
		image = QImage(option.rect.size(), QImage.Format_ARGB32)
		image.fill(QColor('black'))
		painter = QPainter(image)
		self.view.itemDelegate().paint(painter, option, self.model.index(0, 0))
		painter.end()
		return image

	def _colors(self, image):
		return {
			image.pixelColor(x, y).rgba()
			for x in range(image.width()) for y in range(image.height())
		}
