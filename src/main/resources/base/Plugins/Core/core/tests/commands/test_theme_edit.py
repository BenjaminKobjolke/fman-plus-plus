from core.commands.theme_edit import EditTheme, NewThemeFromCurrent, \
	OVERRIDE_NOTE, default_theme_name, opened_message
from unittest import TestCase

class ThemeEditTest(TestCase):
	def test_default_name_is_a_copy_of_the_active_theme(self):
		self.assertEqual('Dracula copy', default_theme_name('Dracula'))
	def test_message_names_the_theme(self):
		message = opened_message('Mine', has_overrides=False)
		self.assertIn("'Mine'", message)
		self.assertNotIn(OVERRIDE_NOTE, message)
	def test_message_warns_about_overrides(self):
		self.assertIn(OVERRIDE_NOTE, opened_message('Mine', has_overrides=True))
	def test_palette_names(self):
		self.assertEqual(('New theme from current',), NewThemeFromCurrent.aliases)
		self.assertEqual(('Edit theme',), EditTheme.aliases)
