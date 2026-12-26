"""Tests for path titles that stay too wide after hiding middle folders."""

from unittest import TestCase
from unittest.mock import patch

from PyQt5.QtCore import QRect, Qt
from PyQt5.QtGui import QFont, QFontMetrics, QImage, QPainter, QTextLayout
from PyQt5.QtWidgets import QApplication, QStyleOptionViewItem

from fman import QuicksearchItem
from fman.impl.path_shortening import ELLIPSIS, shorten_path
from fman.impl.quicksearch import QuicksearchItemRenderer
from fman.impl.quicksearch_elide import elide_title
from fman_unittest.impl.quicksearch_test import (
	_CSS, _bundled_font, _css_with_bold,
)


_LONG_FILENAME = '2026-11-18_letter_to_tax_consultant.pdf'
_LONG_PATH = (
	'01 Personal/Finances/Archive/Taxes/Tax Return/Correspondence/Sent/'
	+ _LONG_FILENAME
)
_FILENAME_END = 'tax_consultant.pdf'
_ELIDED_TITLE_SAMPLE = ELLIPSIS + 'to_' + _FILENAME_END


class QuicksearchElideTest(TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def test_path_title_left_elides_an_overwide_shortened_path(self):
		font = _bundled_font()
		metrics = QFontMetrics(font)
		width = metrics.horizontalAdvance(_ELIDED_TITLE_SAMPLE)
		self.assertGreater(metrics.horizontalAdvance(_LONG_FILENAME), width)
		for separator in ('/', '\\'):
			with self.subTest(separator=separator):
				title = _LONG_PATH.replace('/', separator)
				shortened = shorten_path(
					title, lambda text: metrics.horizontalAdvance(text) <= width
				)
				self.assertIsNotNone(shortened)
				self.assertGreater(metrics.horizontalAdvance(shortened.text), width)

				shown, mapped = elide_title(title, [], font, width)

				self.assertTrue(shown.startswith(ELLIPSIS))
				self.assertTrue(shown.endswith(_FILENAME_END))
				self.assertLessEqual(metrics.horizontalAdvance(shown), width)
				self.assertEqual([], mapped)

	def test_path_title_remaps_matches_after_both_elisions(self):
		font = _bundled_font()
		metrics = QFontMetrics(font)
		expected_suffix = f'Taxes/{ELLIPSIS}/{_LONG_FILENAME}'
		width = metrics.horizontalAdvance(
			f'{ELLIPSIS}/{ELLIPSIS}/{expected_suffix}'
		) + 0.5
		folder_match = _LONG_PATH.index('Taxes')
		file_match = _LONG_PATH.index('consultant')
		highlight = [0, folder_match, file_match, file_match + 1]
		shortened = shorten_path(
			_LONG_PATH, lambda text: metrics.horizontalAdvance(text) <= width,
			keep=highlight,
		)
		self.assertIsNotNone(shortened)
		self.assertGreater(metrics.horizontalAdvance(shortened.text), width)
		self.assertIn('/Taxes/', shortened.text)
		self.assertLess(shortened.shown_index(folder_match), folder_match)
		self.assertLess(shortened.shown_index(file_match), file_match)

		shown, mapped = elide_title(_LONG_PATH, highlight, font, width)

		self.assertTrue(shown.startswith(ELLIPSIS))
		self.assertTrue(shown.endswith(expected_suffix))
		self.assertLessEqual(metrics.horizontalAdvance(shown), width)
		visible_match = shown.index('consultant')
		self.assertEqual(
			[shown.index('Taxes'), visible_match, visible_match + 1], mapped
		)
		self.assertEqual(
			''.join(_LONG_PATH[index] for index in highlight[1:]),
			''.join(shown[index] for index in mapped),
		)

	def test_path_title_preserves_a_shortened_path_that_fits(self):
		font = _bundled_font()
		expected = f'01 Personal/Finances/{ELLIPSIS}/Taxes/{ELLIPSIS}/{_LONG_FILENAME}'
		width = QFontMetrics(font).horizontalAdvance(expected)
		folder_match = _LONG_PATH.index('Taxes')
		file_match = _LONG_PATH.index('consultant')

		shown, mapped = elide_title(
			_LONG_PATH, [0, folder_match, file_match], font, width
		)

		self.assertEqual(expected, shown)
		self.assertEqual(
			[0, expected.index('Taxes'), expected.index('consultant')], mapped
		)

	def test_path_title_renderer_fits_formatted_suffix_beside_hint(self):
		font = _bundled_font()
		title_font = QFont(font)
		title_font.setPointSize(_CSS['title']['font-size_pts'])
		hint_font = QFont(font)
		hint_font.setPointSize(_CSS['hint']['font-size_pts'])
		hint = 'Enter'
		hint_space = QFontMetrics(hint_font).horizontalAdvance(hint)
		hint_space += _CSS['padding-right_px']
		title_space = QFontMetrics(title_font).horizontalAdvance(_ELIDED_TITLE_SAMPLE)
		row_width = (
			title_space + hint_space + _CSS['padding-left_px']
			+ _CSS['padding-right_px']
		)
		file_match = _LONG_PATH.index('consultant')
		item = QuicksearchItem(
			_LONG_PATH, hint=hint,
			highlight=[0, _LONG_PATH.index('Taxes'), file_match, file_match + 1],
		)
		option = QStyleOptionViewItem()
		option.rect = QRect(0, 0, row_width, 40)
		option.font = font
		for bold in (False, True):
			with self.subTest(bold=bold):
				renderer = QuicksearchItemRenderer(item, option, _css_with_bold(bold))
				layout = self._draw_and_capture_title_layout(renderer, option.rect)
				shown = layout.text()

				self.assertTrue(shown.startswith(ELLIPSIS))
				self.assertTrue(shown.endswith(_FILENAME_END))
				weight = QFont.Bold if bold else QFont.Normal
				self.assertEqual(
					[(shown.index('consultant'), 2, weight)],
					[(fmt.start, fmt.length, fmt.format.fontWeight())
					 for fmt in layout.formats()],
				)
				self.assertLessEqual(layout.lineAt(0).naturalTextWidth(), title_space)

	def _draw_and_capture_title_layout(
		self, renderer: QuicksearchItemRenderer, rect: QRect
	) -> QTextLayout:
		layouts = []
		layout_text = renderer._layout_text

		def capture(*args):
			result = layout_text(*args)
			layouts.append(result[0])
			return result

		image = QImage(rect.size(), QImage.Format_ARGB32)
		image.fill(Qt.black)
		painter = QPainter(image)
		try:
			with patch.object(renderer, '_layout_text', side_effect=capture):
				renderer._draw_title(painter)
		finally:
			painter.end()
		return layouts[-1]
