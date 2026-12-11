from fman.impl.hidden_caption import HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT, \
	HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, hit_test, nccalcsize
from unittest import TestCase


class HiddenCaptionTest(TestCase):
	def test_hit_test_returns_all_edge_codes(self):
		rect = (100, 200, 500, 600)
		cases = (
			((100, 200), HTTOPLEFT), ((300, 200), HTTOP),
			((499, 200), HTTOPRIGHT), ((100, 400), HTLEFT),
			((499, 400), HTRIGHT), ((100, 599), HTBOTTOMLEFT),
			((300, 599), HTBOTTOM), ((499, 599), HTBOTTOMRIGHT)
		)
		for point, expected in cases:
			with self.subTest(point=point):
				self.assertEqual(expected, hit_test(*point, rect, 8))
	def test_hit_test_returns_none_in_the_middle(self):
		self.assertIsNone(hit_test(300, 400, (100, 200, 500, 600), 8))
	def test_zero_border_never_returns_an_edge(self):
		for point in ((100, 200), (300, 200), (300, 400), (499, 599)):
			with self.subTest(point=point):
				self.assertIsNone(hit_test(*point, (100, 200, 500, 600), 0))
	def test_nccalcsize_insets_maximized_rect(self):
		self.assertEqual(
			(8, 18, 492, 582), nccalcsize((0, 10, 500, 590), True, 8)
		)
	def test_nccalcsize_leaves_normal_rect_unchanged(self):
		rect = (0, 10, 500, 590)
		self.assertEqual(rect, nccalcsize(rect, False, 8))
