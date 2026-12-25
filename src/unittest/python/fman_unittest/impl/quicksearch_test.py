from unittest import TestCase
from unittest.mock import patch
from os.path import join
import threading

from PyQt5.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PyQt5.QtGui import (
	QColor, QFont, QFontDatabase, QImage, QMouseEvent, QPainter
)
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import (
	QApplication, QProgressBar, QStyleOptionViewItem, QWidget,
)
from PyQt5.QtWidgets import QLabel

from fbs_runtime.platform import is_mac
from fman import QuicksearchItem, QuicksearchExit
from fman.impl.quicksearch import (
	ItemRole, Quicksearch, QuicksearchItemRenderer
)
from fman.impl.quicksearch_elide import (
	bold_highlight_extra_width, elide_title, elide_title_left, shift_highlight,
)
from fman.impl.quicksearch_more_actions import (
	footer_text, is_more_click, more_button_rect,
)
from fman_unittest.impl.test_fonts import FONTS_DIR


# Qt's ControlModifier is the Cmd key on macOS, which fman's binding files
# name 'Cmd' there (Key Bindings (Mac).json binds go_to to Cmd+P).
_PRIMARY = 'Cmd' if is_mac() else 'Ctrl'

_CSS = {
	'border-top-width_px': 0,
	'border-bottom-width_px': 1,
	'padding-top_px': 5,
	'padding-left_px': 7,
	'padding-right_px': 7,
	'title': {
		'font-size_pts': 11,
		'color': QColor('#fff'),
		'highlight': {'color': QColor('#f00'), 'bold': True},
	},
	'hint': {'font-size_pts': 9, 'color': QColor('#aaa')},
	'description': {'font-size_pts': 9, 'color': QColor('#aaa')},
}

def _css_with_bold(bold):
	return {
		**_CSS,
		'title': {
			**_CSS['title'],
			'highlight': {'color': QColor('#f00'), 'bold': bold},
		},
	}

def _bundled_font():
	# The offscreen platform has no system fonts, so its bold looks like regular.
	family = 'Atkinson Hyperlegible'
	for face in ('Regular.ttf', 'Bold.ttf'):
		QFontDatabase.addApplicationFont(join(FONTS_DIR, family, face))
	return QFont(family, 10)


class QuicksearchTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.parent = QWidget()
		self.parent.resize(1600, 900)
		self.parent.setStyleSheet('QListView { min-width: 400px; }')
		self.parent.show()
		self.app.processEvents()
		self.dialog = Quicksearch(
			self.parent, _StubApp(), {}, lambda _query: []
		)
		self.app.processEvents()

	def tearDown(self):
		self.dialog.close()
		self.parent.close()
		self.app.processEvents()

	def _dialog_with_long_items(self, count):
		items = [
			QuicksearchItem(
				'C:/' + '/very_long_folder_name' * 8 + str(i), hint='hint'
			)
			for i in range(count)
		]
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: items
		)
		dialog.show()
		self.app.processEvents()
		self.addCleanup(dialog.close)
		return dialog

	def _apply_palette_font_sizes(self):
		previous_style_sheet = self.app.styleSheet()
		self.addCleanup(self.app.setStyleSheet, previous_style_sheet)
		self.app.setStyleSheet(
			'* { font-size: 20pt; } '
			'Quicksearch QLineEdit { font-size: 16pt; }'
		)

	def test_title_query_and_footer_follow_font_size_hierarchy(self):
		self._apply_palette_font_sizes()
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			title='Command Palette', alt_accept=True
		)
		self.addCleanup(dialog.close)

		self.assertEqual(16, dialog._query.font().pointSizeF())
		self.assertEqual(18, dialog._header.font().pointSizeF())
		self.assertEqual(14, dialog._footer.font().pointSizeF())
		self.assertGreater(
			dialog._header.font().pointSizeF(),
			dialog._query.font().pointSizeF()
		)
		self.assertGreater(
			dialog._query.font().pointSizeF(),
			dialog._footer.font().pointSizeF()
		)

	def test_title_is_sized_without_alternate_accept_footer(self):
		self._apply_palette_font_sizes()
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			title='Command Palette'
		)
		self.addCleanup(dialog.close)

		self.assertEqual(18, dialog._header.font().pointSizeF())
		self.assertFalse(hasattr(dialog, '_footer'))

	def test_progress_row_is_absent_without_callback(self):
		self.assertIsNone(self.dialog.findChild(QProgressBar, 'progress'))

	def test_progress_bar_and_label_update_on_refresh(self):
		state = [(True, 'Indexing 1 file')]
		dialog = Quicksearch(
			self.parent, _StubApp(), {}, lambda _query: [],
			get_progress=lambda: state[0]
		)
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		progress = dialog.findChild(QProgressBar, 'progress')
		label = dialog.findChild(QLabel, 'progress-label')
		self.assertIsNotNone(progress)
		self.assertTrue(progress.isVisible())
		self.assertEqual('Indexing 1 file', label.text())

		state[0] = (False, '2 files')
		dialog._refresh()
		self.assertFalse(progress.isVisible())
		self.assertEqual('2 files', label.text())

		state[0] = (True, 'Indexing 3 files')
		dialog._refresh()
		self.assertTrue(progress.isVisible())
		self.assertEqual('Indexing 3 files', label.text())

		state[0] = (True, '')
		dialog._refresh()
		self.assertTrue(progress.isVisible())
		self.assertTrue(label.isHidden())
		state[0] = (False, '')
		dialog._refresh()
		self.assertTrue(dialog._progress_row.isHidden())

		state[0] = None
		dialog._refresh()
		self.assertTrue(dialog._progress_row.isHidden())

	def _dialog_with_large_items(self, count, scale):
		css = {
			**_CSS,
			'title': {**_CSS['title'], 'font-size_pts': 11 * scale},
			'hint': {**_CSS['hint'], 'font-size_pts': 9 * scale},
			'description': {
				**_CSS['description'], 'font-size_pts': 9 * scale
			},
		}
		items = [QuicksearchItem('Command %d' % i, hint='Ctrl+X')
			for i in range(count)]
		dialog = Quicksearch(
			self.parent, _StubApp(), css, lambda _query: items
		)
		dialog.show()
		self.app.processEvents()
		self.addCleanup(dialog.close)
		return dialog

	def test_long_title_does_not_add_a_horizontal_scrollbar(self):
		dialog = self._dialog_with_long_items(1)
		self.assertFalse(dialog._items.horizontalScrollBar().isVisible())

	def test_title_is_shown_in_a_header_and_window_title_stays_accessible(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [], title='Go To'
		)
		dialog.show()
		self.app.processEvents()

		self.assertEqual('Go To', dialog._header.text())
		self.assertTrue(dialog._header.isVisible())
		self.assertEqual('Quicksearch', dialog.windowTitle())
		dialog.close()

	def test_header_is_hidden_and_accessible_window_title_is_unchanged_without_title(
		self
	):
		self.assertEqual('', self.dialog._header.text())
		self.assertFalse(self.dialog._header.isVisible())
		self.assertEqual('Quicksearch', self.dialog.windowTitle())
	def test_query_exit_accepts_with_text_exit_result(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			query_exit=lambda text: (
				'command_palette' if text.startswith('>') else None
			)
		)
		dialog.show()
		dialog._query.setText('>')

		self.assertEqual(
			QuicksearchExit('>', 'command_palette', from_text=True),
			dialog.get_result()
		)
		self.assertTrue(dialog.isVisible())
		dialog.close()
	def test_query_exit_emits_switching_without_finishing(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			query_exit=lambda _text: 'command_palette'
		)
		finished = []
		switching = []
		dialog.finished.connect(finished.append)
		dialog.switching.connect(lambda: switching.append(True))
		dialog.show()
		dialog._query.setText('>')

		self.assertEqual([True], switching)
		self.assertEqual([], finished)
		self.assertTrue(dialog.isVisible())
		dialog.close()
	def test_query_without_exit_updates_items_and_keeps_dialog_open(self):
		queries = []
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS,
			lambda text: queries.append(text) or [],
			query_exit=lambda text: (
				'command_palette' if text.startswith('>') else None
			)
		)
		dialog.show()
		dialog._query.setText('a')

		self.assertEqual(['', 'a'], queries)
		self.assertTrue(dialog.isVisible())
		self.assertIsNone(dialog.get_result())
		dialog.close()
	def test_select_from_leaves_prefix_unselected(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			query='>abc', select_from=1
		)

		self.assertEqual('abc', dialog._query.selectedText())
		self.assertEqual(4, dialog._query.cursorPosition())
		dialog.close()
	def test_select_from_at_end_places_cursor_without_selection(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			query='abc', select_from=3
		)

		self.assertEqual('', dialog._query.selectedText())
		self.assertEqual(3, dialog._query.cursorPosition())
		dialog.close()
	def test_initial_query_is_selected_by_default(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [], query='abc'
		)

		self.assertEqual('abc', dialog._query.selectedText())
		dialog.close()
	def test_footer_is_visible_only_when_alternate_accept_is_enabled(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [], alt_accept=True
		)
		dialog.show()
		self.app.processEvents()

		self.assertTrue(dialog._footer.isVisible())
		self.assertIn('Enter', dialog._footer.text())
		self.assertIn('Shift+Enter', dialog._footer.text())
		self.assertIn('More actions', dialog._footer.text())
		self.assertFalse(hasattr(self.dialog, '_footer'))
		dialog.close()
	def test_footer_text_names_both_keys_and_actions(self):
		self.assertEqual(
			'Enter: Run - Shift+Enter: More actions', footer_text()
		)
	def test_more_button_hit_test_only_matches_the_button_area(self):
		row = QRect(10, 20, 300, 40)
		button = more_button_rect(row, 7, QFont())

		self.assertTrue(is_more_click(row, button.center(), 7, QFont()))
		self.assertFalse(is_more_click(row, QPointF(20, 40), 7, QFont()))
	def test_renderer_only_reserves_more_button_width_when_enabled(self):
		option = QStyleOptionViewItem()
		option.rect = QRect(0, 0, 300, 40)
		option.font = QFont()
		item = QuicksearchItem('command', hint='Ctrl+X')
		plain = QuicksearchItemRenderer(item, option, _CSS)
		with_more = QuicksearchItemRenderer(item, option, _CSS, show_more=True)

		self.assertEqual(286, plain._get_title_rect().width())
		self.assertLess(
			with_more._get_title_rect().width(),
			plain._get_title_rect().width(),
		)
	def test_clicking_more_button_uses_alternate_accept(self):
		item = QuicksearchItem('command', title='Command')
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [item],
			alt_accept=True
		)
		dialog.show()
		self.app.processEvents()
		index = dialog._items.model().index(0, 0)
		row = dialog._items.visualRect(index)
		font = QFont(dialog._items.font())
		font.setPointSize(int(_CSS['hint']['font-size_pts']))
		button = more_button_rect(row, 7, font)
		dialog._last_click_pos = lambda: button.center()

		dialog._on_item_clicked(index)

		self.assertEqual(('', 'command', True), dialog.get_result())
		dialog.close()
	def test_clicking_title_uses_normal_accept(self):
		item = QuicksearchItem('command', title='Command')
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [item],
			alt_accept=True
		)
		dialog.show()
		self.app.processEvents()
		index = dialog._items.model().index(0, 0)
		row = dialog._items.visualRect(index)
		dialog._last_click_pos = lambda: QPointF(
			row.left() + 10, row.center().y()
		)

		dialog._on_item_clicked(index)

		self.assertEqual(('', 'command', False), dialog.get_result())
		dialog.close()

	def test_header_shows_a_two_line_title(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [], title='Pack\nfiles'
		)
		dialog.show()
		self.app.processEvents()

		self.assertEqual('Pack\nfiles', dialog._header.text())
		self.assertTrue(dialog._header.isVisible())
		dialog.close()

	def test_exit_key_returns_query_and_switch_command(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			exit_keys={_PRIMARY + '+P': 'go_to'}
		)
		finished = []
		switching = []
		dialog.finished.connect(finished.append)
		dialog.switching.connect(lambda: switching.append(True))
		dialog.show()
		QTest.keyClicks(dialog._query, 'abc')
		QTest.keyClick(dialog._query, Qt.Key_P, Qt.ControlModifier)
		self.app.processEvents()

		self.assertEqual(QuicksearchExit('abc', 'go_to'), dialog.get_result())
		self.assertTrue(dialog.isVisible())
		self.assertEqual(0, dialog.result())
		self.assertEqual([True], switching)
		self.assertEqual([], finished)
		dialog.close()

	def test_exit_key_mapped_to_none_closes_without_result(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			exit_keys={_PRIMARY + '+Shift+P': None}
		)
		dialog.show()
		QTest.keyClick(
			dialog._query, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier
		)
		self.app.processEvents()

		self.assertIsNone(dialog.get_result())
		self.assertFalse(dialog.isVisible())
		dialog.close()

	def test_exit_keys_do_not_intercept_plain_text(self):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: [],
			exit_keys={'Ctrl+P': 'go_to'}
		)
		dialog.show()
		QTest.keyClick(dialog._query, Qt.Key_P)
		self.app.processEvents()

		self.assertEqual('p', dialog._query.text())
		self.assertTrue(dialog.isVisible())
		dialog.close()

	def test_ctrl_p_without_exit_keys_keeps_normal_result_shape(self):
		dialog = Quicksearch(self.parent, _StubApp(), _CSS, lambda _query: [])
		dialog.show()
		QTest.keyClicks(dialog._query, 'abc')
		QTest.keyClick(dialog._query, Qt.Key_P, Qt.ControlModifier)
		self.assertTrue(dialog.isVisible())
		QTest.keyClick(dialog._query, Qt.Key_Return)
		self.app.processEvents()

		self.assertEqual(('abc', None), dialog.get_result())
		dialog.close()

	def test_single_long_item_is_fully_visible(self):
		dialog = self._dialog_with_long_items(1)
		self.assertGreaterEqual(
			dialog._items.viewport().height(), dialog._items.sizeHintForRow(0)
		)

	def test_last_of_several_long_items_is_fully_visible(self):
		dialog = self._dialog_with_long_items(3)
		self.assertGreaterEqual(
			dialog._items.viewport().height(),
			3 * dialog._items.sizeHintForRow(0),
		)
		self.assertFalse(dialog._items.verticalScrollBar().isVisible())

	def test_large_font_keeps_seven_rows_visible(self):
		dialog = self._dialog_with_large_items(60, 2)
		row_height = dialog._items.sizeHintForRow(0)

		self.assertGreaterEqual(dialog._items.viewport().height(), 7 * row_height)
		self.assertLessEqual(
			dialog._items.mapTo(dialog, dialog._items.rect().bottomLeft()).y(),
			dialog.height(),
		)

	def test_large_font_dialog_fits_short_parent_with_one_full_row(self):
		self.parent.resize(1600, 300)
		dialog = self._dialog_with_large_items(60, 3)
		row_height = dialog._items.sizeHintForRow(0)

		self.assertLessEqual(dialog.height(), self.parent.height())
		self.assertGreaterEqual(dialog._items.viewport().height(), row_height)
		self.assertLessEqual(
			dialog._items.mapTo(dialog, dialog._items.rect().bottomLeft()).y(),
			dialog.height(),
		)
	def test_alternate_accept_footer_fits_short_parent_with_one_full_row(self):
		self.parent.resize(1600, 300)
		css = {
			**_CSS,
			'title': {**_CSS['title'], 'font-size_pts': 33},
			'hint': {**_CSS['hint'], 'font-size_pts': 27},
			'description': {
				**_CSS['description'], 'font-size_pts': 27
			},
		}
		dialog = Quicksearch(
			self.parent, _StubApp(), css,
			lambda _query: [QuicksearchItem(str(i)) for i in range(60)],
			alt_accept=True,
		)
		dialog.show()
		self.app.processEvents()
		row_height = dialog._items.sizeHintForRow(0)

		self.assertTrue(dialog._footer.isVisible())
		self.assertLessEqual(dialog.height(), self.parent.height())
		self.assertGreaterEqual(dialog._items.viewport().height(), row_height)
		dialog.close()

	def test_long_title_row_fits_the_list_width(self):
		dialog = self._dialog_with_long_items(1)
		self.assertLessEqual(
			dialog._items.visualRect(dialog._items.model().index(0, 0)).width(),
			dialog._items.viewport().width(),
		)

	def test_bold_highlight_formats_are_bold_and_colored(self):
		fmt = self._highlight_formats(_CSS)[0].format
		self.assertEqual(QFont.Bold, fmt.fontWeight())
		self.assertEqual(QColor('#f00'), fmt.foreground().color())

	def test_highlight_formats_stay_normal_weight_when_not_bold(self):
		fmt = self._highlight_formats(_css_with_bold(False))[0].format
		self.assertEqual(QFont.Normal, fmt.fontWeight())

	def _highlight_formats(self, css):
		option = QStyleOptionViewItem()
		option.rect = QRect(0, 0, 300, 40)
		option.font = QFont()
		renderer = QuicksearchItemRenderer(QuicksearchItem('abcdef'), option, css)
		formats = renderer._get_highlight_formats([2, 3])
		self.assertEqual(1, len(formats))
		return formats

	def test_bold_highlight_draws_the_matched_letters_bold(self):
		# Qt ignores the weight of QTextLayout.draw() selections, which hid the bold.
		self.assertGreater(self._title_ink(True), self._title_ink(False))

	def _title_ink(self, bold):
		option = QStyleOptionViewItem()
		option.rect = QRect(0, 0, 400, 40)
		option.font = _bundled_font()
		item = QuicksearchItem('alpha marker', highlight=[0, 1, 2, 3, 4])
		image = QImage(400, 40, QImage.Format_ARGB32)
		image.fill(Qt.black)
		painter = QPainter(image)
		QuicksearchItemRenderer(item, option, _css_with_bold(bold))._draw_title(painter)
		painter.end()
		return sum(
			QColor(image.pixel(x, y)).red() > 128
			for x in range(400) for y in range(40)
		)

	def test_bold_highlight_extra_width_is_zero_without_highlight(self):
		self.assertEqual(0, bold_highlight_extra_width('alpha', [], QFont()))

	def test_bold_highlight_extra_width_is_positive_for_a_highlighted_word(self):
		width = bold_highlight_extra_width(
			'alpha marker', [0, 1, 2, 3, 4], _bundled_font()
		)
		self.assertGreater(width, 0)

	def test_shift_highlight_drops_hidden_chars_and_moves_visible_chars(self):
		self.assertEqual([2, 3], shift_highlight([0, 1, 10, 11], 9))
		self.assertEqual([3], shift_highlight([3], 0))

	def test_elide_title_left_leaves_a_fitting_title_unchanged(self):
		font = QFont()
		shown, removed = elide_title_left('short', font, 1000)
		self.assertEqual(('short', 0), (shown, removed))

	def test_elide_title_left_keeps_the_end_of_an_overlong_title(self):
		font = QFont()
		shown, removed = elide_title_left('a very long folder name', font, 100)
		self.assertTrue(shown.startswith('…'))
		self.assertTrue(shown.endswith('name'))
		self.assertGreater(removed, 0)

	def test_elide_title_left_accepts_a_fractional_width(self):
		font = QFont()
		shown, removed = elide_title_left('a very long folder name', font, 100.5)
		self.assertTrue(shown.startswith('…'))
		self.assertTrue(shown.endswith('name'))
		self.assertGreater(removed, 0)

	def test_path_title_preserves_a_fitting_title_and_highlight(self):
		title = r'C:\a\b\c'
		shown, highlight = elide_title(title, [3], QFont(), 1000)

		self.assertEqual((title, [3]), (shown, highlight))

	def test_path_title_shortens_a_long_path_keeping_both_ends(self):
		title = r'C:\Users\bob\Documents\Projects\fman\src'
		shown, _highlight = elide_title(title, [], QFont(), 180)

		self.assertIn('…', shown)
		self.assertTrue(shown.startswith(r'C:\Users'))
		self.assertTrue(shown.endswith(r'\src'))

	def test_path_title_keeps_and_remaps_a_highlighted_folder(self):
		title = r'C:\Users\bob\Documents\Projects\fman\src'
		highlight = title.index('Projects') + 2
		shown, mapped = elide_title(title, [highlight], QFont(), 180)

		self.assertIn('Projects', shown)
		self.assertEqual(title[highlight], shown[mapped[0]])

	def test_path_title_left_elides_non_path_titles(self):
		shown, _highlight = elide_title(
			'a very long folder name', [], QFont(), 100
		)

		self.assertTrue(shown.startswith('…'))
		self.assertTrue(shown.endswith('name'))

	def test_resize_to_widens_and_keeps_the_dialog_centered(self):
		default_width = self.dialog.width()
		center = self.dialog.x() + default_width / 2
		self.dialog._resize_to(default_width + 200)
		self.assertEqual(default_width + 200, self.dialog.width())
		self.assertEqual(center, self.dialog.x() + self.dialog.width() / 2)

	def test_resize_to_can_shrink_back_to_default_after_widening(self):
		default_width = self.dialog.width()
		self.dialog._resize_to(default_width + 200)
		self.dialog._resize_to(default_width)
		self.assertEqual(default_width, self.dialog.width())

	def test_resize_to_does_not_shrink_below_default(self):
		default_width = self.dialog.width()
		self.dialog._resize_to(default_width - 100)
		self.assertEqual(default_width, self.dialog.width())

	def test_resize_to_caps_at_parent_width(self):
		self.dialog._resize_to(5000)
		self.assertEqual(self.parent.width(), self.dialog.width())
	def test_default_dialog_width_fits_narrow_parent(self):
		self.parent.resize(300, 900)
		dialog = Quicksearch(
			self.parent, _StubApp(), {}, lambda _query: [], title='Go To'
		)
		self.assertLessEqual(dialog._default_dialog_width, self.parent.width())
		dialog.close()

	def test_request_refresh_updates_items_for_current_query_and_keeps_selection(self):
		items = [QuicksearchItem('first'), QuicksearchItem('selected')]
		queries = []
		def get_items(query):
			queries.append(query)
			return items
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, get_items, query='current query'
		)
		dialog.show()
		dialog._items.setCurrentIndex(dialog._items.model().index(1, 0))
		items[:] = [QuicksearchItem('new'), QuicksearchItem('selected')]

		dialog.request_refresh()
		self.app.processEvents()

		self.assertEqual('current query', dialog._query.text())
		self.assertEqual('current query', queries[-1])
		self.assertEqual('selected', dialog._curr_items[
			dialog._items.currentIndex().row()
		].value)

	def test_request_refresh_selects_first_item_when_selected_value_disappears(self):
		items = [QuicksearchItem('selected')]
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: items
		)
		dialog.show()
		dialog._items.setCurrentIndex(dialog._items.model().index(0, 0))
		items[:] = [QuicksearchItem('first'), QuicksearchItem('second')]

		dialog.request_refresh()
		self.app.processEvents()

		self.assertEqual('first', dialog._curr_items[
			dialog._items.currentIndex().row()
		].value)

	def test_request_refresh_from_thread_runs_get_items_on_gui_thread(self):
		threads = []
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS,
			lambda _query: threads.append(threading.get_ident()) or []
		)
		threads.clear()
		dialog.show()
		worker = threading.Thread(target=dialog.request_refresh)
		worker.start()
		worker.join()

		self.app.processEvents()

		self.assertEqual([threading.get_ident()], threads)

	def test_request_refresh_after_close_does_not_raise(self):
		self.dialog.show()
		self.dialog.close()

		self.dialog.request_refresh()
		self.app.processEvents()

	def test_dragging_right_grip_widens_by_twice_the_drag_distance(self):
		self.dialog.show()
		self.app.processEvents()
		start_width = self.dialog.width()
		grip = self.dialog._right_grip
		start = grip.rect().center()
		QTest.mousePress(grip, Qt.LeftButton, pos=start)
		self.assertIsNotNone(grip._start_x)
		move_to = start + QPoint(40, 0)
		global_x = grip._start_x + 40
		global_y = grip.mapToGlobal(start).y()
		global_pos = QPointF(global_x, global_y)
		QTest.mouseMove(grip, move_to)
		# Offscreen QtTest moves the cursor but may omit the held-button move.
		move_event = QMouseEvent(
			QEvent.MouseMove, QPointF(move_to), global_pos, Qt.NoButton,
			Qt.LeftButton, Qt.NoModifier
		)
		self.app.sendEvent(grip, move_event)
		self.assertEqual(start_width + 80, self.dialog.width())
		release_pos = grip.mapFromGlobal(QPoint(global_x, global_y))
		QTest.mouseRelease(grip, Qt.LeftButton, pos=release_pos)
		self.app.processEvents()
		self.assertEqual(start_width + 2 * 40, self.dialog.width())


class PendingResultsTest(TestCase):
	"""get_items returns None while a search has no rows for the text yet."""
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		# No test waits for this timer: _time_out() ends the wait by hand.
		self._patch_timeout(60 * 1000)
		self.parent = QWidget()
		self.parent.resize(1600, 900)
		self.parent.show()
		self.addCleanup(self.parent.close)
		self.items = self._rows('old 0', 'old 1', 'old 2')
		self.progress = None
		self.dialog = self._open()

	def test_waiting_search_keeps_rows_and_height(self):
		height = self.dialog.height()
		self._type_pending('a')
		self.assertEqual(['old 0', 'old 1', 'old 2'], self._shown())
		self.assertEqual(height, self.dialog.height())

	def test_waiting_search_updates_the_progress_row(self):
		self.progress = (True, 'Searching')
		self._type_pending('a')
		self.assertTrue(self.dialog._progress_row.isVisible())
		self.assertEqual('Searching', self.dialog._progress_label.text())

	def test_popup_opened_with_a_waiting_search_is_as_high_as_an_empty_one(self):
		self.items = []
		empty = self._open()
		self.items = None
		self.assertEqual(empty.height(), self._open().height())

	def test_new_rows_put_the_cursor_on_row_0(self):
		self._type_pending('a')
		self._results('new', 'old 0')
		self.assertEqual(['new', 'old 0'], self._shown())
		self.assertEqual('new', self._selected())

	def test_later_rows_for_the_same_text_keep_the_selected_value(self):
		self._type_pending('a')
		self._results('new 0', 'new 1')
		self._key(Qt.Key_Down)
		self._results('better', 'new 0', 'new 1')
		self.assertEqual('new 1', self._selected())

	def test_picked_old_row_stays_selected_when_the_new_rows_have_it(self):
		self._type_pending('a')
		self._key(Qt.Key_Down)
		self._results('new', 'old 0', 'old 1')
		self.assertEqual('old 1', self._selected())

	def test_old_rows_are_cleared_after_the_timeout(self):
		self._patch_timeout(10)
		dialog = self._open()
		cleared = QSignalSpy(dialog._old_rows_timer.timeout)
		self.items = None
		QTest.keyClicks(dialog._query, 'a')
		self.assertEqual(3, len(dialog._curr_items))
		self.assertTrue(cleared.wait(5000))
		self.assertEqual([], dialog._curr_items)
		self.assertEqual(0, dialog._items.model().rowCount())

	def test_typing_restarts_the_timeout_and_a_refresh_does_not(self):
		timer = self.dialog._old_rows_timer
		with patch.object(timer, 'start', wraps=timer.start) as start:
			self._type_pending('a')
			self.assertEqual(1, start.call_count)
			self._refresh()
			self.assertEqual(1, start.call_count)
			self._type_pending('b')
			self.assertEqual(2, start.call_count)
		self.assertTrue(timer.isActive())

	def test_refresh_after_the_timeout_does_not_start_it_again(self):
		self._type_pending('a')
		self._time_out()
		self._refresh()
		self.assertFalse(self.dialog._old_rows_timer.isActive())

	def test_results_and_closing_stop_the_timeout(self):
		timer = self.dialog._old_rows_timer
		self._type_pending('a')
		self._results()
		self.assertFalse(timer.isActive())
		self._type_pending('b')
		self.dialog.close()
		self.assertFalse(timer.isActive())

	def test_enter_on_old_rows_accepts_the_new_first_row(self):
		self._type_pending('a')
		self._key(Qt.Key_Return)
		self.assertTrue(self.dialog.isVisible())
		self._refresh()
		self.assertTrue(self.dialog.isVisible())
		self._results('new', 'old 0')
		self.assertFalse(self.dialog.isVisible())
		self.assertEqual(('a', 'new', False), self.dialog.get_result())

	def test_enter_accepts_rows_that_arrived_without_a_refresh(self):
		self._type_pending('a')
		self.items = self._rows('new')
		self._key(Qt.Key_Return)
		self.assertEqual(('a', 'new', False), self.dialog.get_result())

	def test_enter_after_the_timeout_accepts_the_new_first_row(self):
		self._type_pending('a')
		self._key(Qt.Key_Down)
		self._time_out()
		self._key(Qt.Key_Return)
		self.assertTrue(self.dialog.isVisible())
		self._results('new')
		self.assertEqual(('a', 'new', False), self.dialog.get_result())

	def test_waiting_shift_enter_stays_the_alternate_accept(self):
		self._type_pending('a')
		self._key(Qt.Key_Return, Qt.ShiftModifier)
		self.assertTrue(self.dialog.isVisible())
		self._results('new')
		self.assertEqual(('a', 'new', True), self.dialog.get_result())

	def test_waiting_enter_returns_no_value_for_an_empty_final_result(self):
		self._type_pending('a')
		self._key(Qt.Key_Return)
		self._results()
		self.assertFalse(self.dialog.isVisible())
		self.assertEqual(('a', None, False), self.dialog.get_result())

	def test_another_letter_cancels_a_waiting_enter(self):
		self._type_pending('a')
		self._key(Qt.Key_Return)
		self._type_pending('b')
		self._results('new')
		self.assertTrue(self.dialog.isVisible())
		self.assertIsNone(self.dialog.get_result())

	def test_switching_away_cancels_a_waiting_enter(self):
		dialog = self._open(exit_keys={'F5': 'go_to'})
		self.items = None
		QTest.keyClicks(dialog._query, 'a')
		QTest.keyClick(dialog._query, Qt.Key_Return)
		QTest.keyClick(dialog._query, Qt.Key_F5)
		self.items = self._rows('new')
		dialog._refresh()
		self.assertEqual(QuicksearchExit('a', 'go_to'), dialog.get_result())

	def test_click_on_an_old_row_accepts_that_row(self):
		self._type_pending('a')
		self._click_second_row()
		self.assertEqual(('a', 'old 1', False), self.dialog.get_result())

	def test_arrow_and_enter_accept_the_picked_old_row(self):
		self._type_pending('a')
		self._key(Qt.Key_Down)
		self._key(Qt.Key_Return)
		self.assertEqual(('a', 'old 1', False), self.dialog.get_result())

	def test_arrow_before_the_last_letter_does_not_pick_an_old_row(self):
		self._key(Qt.Key_Down)
		self._type_pending('a')
		self._key(Qt.Key_Return)
		self.assertTrue(self.dialog.isVisible())

	def test_tab_does_not_complete_to_an_old_row(self):
		completed = []
		dialog = self._open(
			get_tab_completion=lambda _query, item: completed.append(item)
		)
		self.items = None
		QTest.keyClicks(dialog._query, 'a')
		QTest.keyClick(dialog._query, Qt.Key_Tab)
		self.assertEqual([None], completed)

	def test_typing_hold_keeps_order_and_height_through_result_updates(self):
		self._open_hold()
		rows, height = self._shown(), self.dialog.height()
		self.items = None
		QTest.keyClicks(self.dialog._query, 'a')
		self.assertEqual(rows, self._shown())
		self.assertEqual(height, self.dialog.height())
		for values in [('partial', 'second'), ('complete',), ()]:
			with self.subTest(values=values):
				self._results(*values)
				self.assertEqual(rows, self._shown())
				self.assertEqual(height, self.dialog.height())
		self._expire_hold()
		self.assertEqual([], self._shown())
		self.assertLess(self.dialog.height(), height)

	def test_typing_hold_restarts_for_insert_delete_and_replace_only(self):
		self._open_hold()
		timer = self.dialog._typing_hold._timer
		with patch.object(timer, 'start', wraps=timer.start) as start:
			QTest.keyClicks(self.dialog._query, 'ab')
			self.assertEqual(2, start.call_count)
			self._key(Qt.Key_Backspace)
			self.assertEqual(3, start.call_count)
			self.dialog._query.selectAll()
			QTest.keyClicks(self.dialog._query, 'c')
			self.assertEqual(4, start.call_count)
			self.dialog._query.setText('c')
			self.progress = (True, 'Searching')
			self._results('new')
			self.assertEqual(4, start.call_count)
		self.assertEqual('Searching', self.dialog._progress_label.text())
		self.assertEqual(['old 0', 'old 1', 'old 2'], self._shown())
		self._expire_hold()
		self.assertEqual(['new'], self._shown())

	def test_typing_hold_timer_reads_latest_results_without_a_refresh(self):
		self._patch_timeout(25)
		self._open_hold()
		expired = QSignalSpy(self.dialog._typing_hold._timer.timeout)
		self.items = None
		QTest.keyClicks(self.dialog._query, 'a')
		self.items = self._rows('new')
		self.assertEqual(['old 0', 'old 1', 'old 2'], self._shown())
		self.assertTrue(expired.wait(1000))
		self.assertEqual(['new'], self._shown())
		self.assertFalse(self.dialog._old_rows_timer.isActive())

	def test_typing_hold_displays_first_results_without_waiting(self):
		self.items = None
		self._open_hold()
		QTest.keyClicks(self.dialog._query, 'a')
		self.assertFalse(self.dialog._typing_hold.active)
		self._results('first')
		self.assertEqual(['first'], self._shown())

	def test_typing_hold_expires_once_when_provider_is_still_pending(self):
		self._open_hold()
		self._type_pending('a')
		self.assertFalse(self.dialog._old_rows_timer.isActive())
		self._expire_hold()
		self.assertEqual([], self._shown())
		self._refresh()
		self.assertFalse(self.dialog._old_rows_timer.isActive())
		self._results('new')
		self.assertEqual(['new'], self._shown())

	def test_typing_hold_enter_reads_ready_results_without_a_refresh(self):
		for values, value in [(('new',), 'new'), ((), None)]:
			with self.subTest(values=values):
				self.items = self._rows('old')
				self._open_hold()
				self._type_pending('a')
				self.items = self._rows(*values)
				self._key(Qt.Key_Return)
				self.assertEqual(('a', value, False), self.dialog.get_result())
				self.assertFalse(self.dialog._typing_hold.active)

	def test_typing_hold_shift_enter_waits_when_the_latest_query_is_pending(self):
		self._open_hold()
		self._type_pending('a')
		self._key(Qt.Key_Return, Qt.ShiftModifier)
		self.assertTrue(self.dialog.isVisible())
		self.assertFalse(self.dialog._typing_hold.active)
		self.assertFalse(self.dialog._old_rows_timer.isActive())
		self._results('new')
		self.assertEqual(('a', 'new', True), self.dialog.get_result())

	def test_typing_after_enter_cancels_acceptance_of_the_pending_query(self):
		self._open_hold()
		self._type_pending('a')
		self._key(Qt.Key_Return)
		self._type_pending('b')
		self._results('new')
		self.assertTrue(self.dialog.isVisible())
		self.assertIsNone(self.dialog.get_result())
		self.assertEqual(['new'], self._shown())

	def test_typing_hold_tab_ignores_outdated_rows_when_results_are_ready(self):
		completed = []
		self._open_hold(get_tab_completion=lambda _query, row: completed.append(row))
		self.items = self._rows('new')
		QTest.keyClicks(self.dialog._query, 'a')
		self._key(Qt.Key_Tab)
		self.assertEqual([None], completed)

	def test_typing_hold_allows_clicking_and_selecting_retained_rows(self):
		def select_second_row():
			self._key(Qt.Key_Down)
			self._refresh()
			self._key(Qt.Key_Return)

		for pick in (self._click_second_row, select_second_row):
			with self.subTest(pick=pick.__name__):
				self.items = self._rows('old 0', 'old 1')
				self._open_hold()
				self.items = self._rows('new')
				QTest.keyClicks(self.dialog._query, 'a')
				pick()
				self.assertEqual(('a', 'old 1', False), self.dialog.get_result())
				self.assertFalse(self.dialog._typing_hold.active)

	def test_typing_hold_stops_on_escape_and_switching(self):
		for key, result in [(Qt.Key_Escape, None),
		                    (Qt.Key_F5, QuicksearchExit('a', 'go_to'))]:
			with self.subTest(key=key):
				self.items = self._rows('old')
				self._open_hold(exit_keys={'F5': 'go_to'})
				self._type_pending('a')
				self._key(key)
				self.assertFalse(self.dialog._typing_hold.active)
				self.assertEqual(result, self.dialog.get_result())
		self._open_hold(query='unrelated')
		self.assertEqual([], self._shown())
		self._results('first')
		self.assertEqual(['first'], self._shown())

	def _click_second_row(self):
		row = self.dialog._items.visualRect(
			self.dialog._items.model().index(1, 0)
		)
		self.dialog._last_click_pos = lambda: QPointF(
			row.left() + 10, row.center().y()
		)
		QTest.mouseClick(
			self.dialog._items.viewport(), Qt.LeftButton,
			pos=QPoint(row.left() + 10, row.center().y())
		)

	def _open_hold(self, **kwargs):
		self.dialog.close()
		self.dialog = self._open(hold_results_while_typing=True, **kwargs)

	def _expire_hold(self):
		timer = self.dialog._typing_hold._timer
		self.assertTrue(timer.isActive())
		timer.stop()
		timer.timeout.emit()

	def _patch_timeout(self, milliseconds):
		patcher = patch(
			'fman.impl.quicksearch.OLD_ROWS_MS', milliseconds
		)
		patcher.start()
		self.addCleanup(patcher.stop)

	def _open(self, **kwargs):
		dialog = Quicksearch(
			self.parent, _StubApp(), _CSS, lambda _query: self.items,
			alt_accept=True, get_progress=lambda: self.progress, **kwargs
		)
		self.addCleanup(dialog.close)
		dialog.show()
		self.app.processEvents()
		return dialog

	@staticmethod
	def _rows(*values):
		return [QuicksearchItem(value) for value in values]

	def _type_pending(self, letter):
		self.items = None
		QTest.keyClicks(self.dialog._query, letter)

	def _results(self, *values):
		self.items = self._rows(*values)
		self._refresh()

	def _refresh(self):
		self.dialog.request_refresh()
		self.app.processEvents()

	def _time_out(self):
		self.dialog._old_rows_timer.stop()
		self.dialog._old_rows_timer.timeout.emit()

	def _key(self, key, modifiers=Qt.NoModifier):
		QTest.keyClick(self.dialog._query, key, modifiers)

	def _shown(self):
		model = self.dialog._items.model()
		return [
			model.data(model.index(row, 0), ItemRole).value
			for row in range(model.rowCount())
		]

	def _selected(self):
		return self._shown()[self.dialog._items.currentIndex().row()]


class _StubApp:
	def exit(self, _code):
		pass
