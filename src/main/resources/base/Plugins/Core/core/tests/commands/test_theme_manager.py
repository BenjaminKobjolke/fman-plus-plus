from collections import namedtuple
from core.commands.theme import CURRENT_HINT
from core.commands.theme_manager import (
	ManageThemes, ThemeAction, get_manager_items, theme_actions, theme_hint,
)
from unittest import TestCase

ThemeInfo = namedtuple('ThemeInfo', 'name user_file bundled')

_BUNDLED = ThemeInfo('Bundled', None, True)
_USER = ThemeInfo('Mine', 'Mine.json', False)
_OVERRIDE = ThemeInfo('Dracula', 'Dracula.json', True)
_BUILT_IN = ThemeInfo('Monokai', None, False)

class ThemeHintTest(TestCase):
	def test_all_states_with_and_without_current_marker(self):
		for info, hint in (
			(_OVERRIDE, 'yours, overrides bundled'),
			(_USER, 'yours'), (_BUNDLED, 'bundled'), (_BUILT_IN, 'built-in')
		):
			with self.subTest(info=info):
				self.assertEqual(hint, theme_hint(info, 'Other'))
				self.assertEqual(
					hint + ', ' + CURRENT_HINT, theme_hint(info, info.name)
				)

class ThemeActionsTest(TestCase):
	def test_apply_is_hidden_for_current_theme(self):
		self.assertNotIn(ThemeAction.APPLY, theme_actions(_BUNDLED, 'Bundled'))
		self.assertIn(ThemeAction.APPLY, theme_actions(_BUNDLED, 'Other'))

	def test_revert_and_delete_are_limited_to_their_theme_states(self):
		self.assertIn(ThemeAction.REVERT, theme_actions(_OVERRIDE, 'Other'))
		self.assertNotIn(ThemeAction.DELETE, theme_actions(_OVERRIDE, 'Other'))
		self.assertIn(ThemeAction.DELETE, theme_actions(_USER, 'Other'))
		self.assertNotIn(ThemeAction.REVERT, theme_actions(_USER, 'Other'))
		self.assertNotIn(ThemeAction.REVERT, theme_actions(_BUNDLED, 'Other'))
		self.assertNotIn(ThemeAction.DELETE, theme_actions(_BUILT_IN, 'Other'))

class GetManagerItemsTest(TestCase):
	def test_filters_and_marks_current_theme_hint(self):
		items = get_manager_items(
			[_OVERRIDE, _BUNDLED, _USER, _BUILT_IN], 'Dracula', 'drac'
		)
		self.assertEqual(['Dracula'], [item.value.name for item in items])
		self.assertEqual('yours, overrides bundled, ' + CURRENT_HINT, items[0].hint)

class ManageThemesTest(TestCase):
	def test_palette_alias(self):
		self.assertEqual(('Manage themes',), ManageThemes.aliases)
