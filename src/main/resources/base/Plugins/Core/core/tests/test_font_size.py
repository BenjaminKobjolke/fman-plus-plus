from core.font_size import clamp_font_size, current_font_size, \
	MAX_FONT_SIZE, MIN_FONT_SIZE
from unittest import TestCase
from unittest.mock import patch

class CurrentFontSizeTest(TestCase):
	def test_prefers_saved_override(self):
		with patch('core.font_size.get_saved_font_size', return_value=14):
			self.assertEqual(14, current_font_size('key', lambda: None))
	def test_falls_back_to_rendered_font(self):
		with patch('core.font_size.get_saved_font_size', return_value=None), \
				patch('core.font_size.effective_font_size', return_value=12):
			self.assertEqual(12, current_font_size('key', lambda: None))
	def test_falls_back_to_saved_secondary_key_before_rendered_font(self):
		with patch('core.font_size.get_saved_font_size',
				side_effect=lambda key: {'pane': 14}.get(key)), \
				patch('core.font_size.effective_font_size', return_value=12):
			self.assertEqual(
				14, current_font_size('viewer', lambda: None, 'pane')
			)

class ClampFontSizeTest(TestCase):
	def test_steps_up(self):
		self.assertEqual(10, clamp_font_size(9, +1))
	def test_steps_down(self):
		self.assertEqual(8, clamp_font_size(9, -1))
	def test_clamps_at_minimum(self):
		self.assertEqual(
			MIN_FONT_SIZE, clamp_font_size(MIN_FONT_SIZE, -1)
		)
	def test_clamps_at_maximum(self):
		self.assertEqual(
			MAX_FONT_SIZE, clamp_font_size(MAX_FONT_SIZE, +1)
		)
