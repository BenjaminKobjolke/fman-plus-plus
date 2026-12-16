from collections import namedtuple
from core.commands.theme import CURRENT_HINT
from core.commands.theme_manager import (
	ManageThemes, ThemeAction, get_manager_items, theme_actions, theme_hint,
)
from core.tests.commands import FakeWindow
from fman import NO, YES
from unittest import TestCase
from unittest.mock import patch

_MODULE = 'core.commands.theme_manager.'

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

	def _run(self, infos, current, picks, answers=(), trash_error=None):
		infos = list(infos)
		current_theme = [current]
		picks = iter(picks)
		answers = iter(answers)
		shown = []
		shown_labels = []
		quicksearch_calls = []
		window = FakeWindow()

		def quicksearch(get_items, **kwargs):
			items = get_items('')
			quicksearch_calls.append(kwargs)
			shown.append([item.value for item in items])
			shown_labels.append([item.title for item in items])
			if len(quicksearch_calls) % 2 == 0:
				query_items = get_items('query')
				self.assertEqual(
					[item.value for item in items],
					[item.value for item in query_items]
				)
			choice = next(picks)
			return None if choice is None else ('', choice)

		def set_theme(name):
			current_theme[0] = name

		def show_alert(*_args, **_kwargs):
			return next(answers, None)

		def move_to_trash(path):
			if trash_error:
				raise trash_error
			for index, info in enumerate(infos):
				if info.user_file == path:
					if info.bundled:
						infos[index] = ThemeInfo(info.name, None, True)
					else:
						infos.pop(index)
					break

		with patch(_MODULE + 'get_theme_files', autospec=True,
					side_effect=lambda: list(infos)), \
				patch(_MODULE + 'get_theme', autospec=True,
					side_effect=lambda: current_theme[0]), \
				patch(_MODULE + 'show_quicksearch', autospec=True,
					side_effect=quicksearch), \
				patch(_MODULE + 'show_alert', autospec=True,
					side_effect=show_alert) as alert, \
				patch(_MODULE + 'set_theme', autospec=True,
					side_effect=set_theme) as set_theme_mock, \
				patch(_MODULE + 'reload_panes', autospec=True) as reload_panes_mock, \
				patch(_MODULE + 'trash.move_to_trash', autospec=True,
					side_effect=move_to_trash) as trash_mock, \
				patch(_MODULE + 'open_theme', autospec=True) as open_theme_mock, \
				patch(_MODULE + 'get_editable_theme_file', autospec=True,
					return_value='theme.json') as editable_theme_file:
			ManageThemes(window)()
		return (
			infos, current_theme, shown, quicksearch_calls, alert, set_theme_mock,
			reload_panes_mock, trash_mock, open_theme_mock, shown_labels, window,
			editable_theme_file
		)

	def test_action_provider_opens_for_every_theme_state_and_query(self):
		for info, current, expected in (
			(_BUNDLED, 'Other', [ThemeAction.APPLY, ThemeAction.EDIT]),
			(_BUNDLED, 'Bundled', [ThemeAction.EDIT]),
			(_BUILT_IN, 'Other', [ThemeAction.APPLY, ThemeAction.EDIT]),
			(_BUILT_IN, 'Monokai', [ThemeAction.EDIT]),
			(_OVERRIDE, 'Other',
			 [ThemeAction.APPLY, ThemeAction.EDIT, ThemeAction.REVERT]),
			(_OVERRIDE, 'Dracula', [ThemeAction.EDIT, ThemeAction.REVERT]),
			(_USER, 'Other', [ThemeAction.APPLY, ThemeAction.EDIT, ThemeAction.DELETE]),
			(_USER, 'Mine', [ThemeAction.EDIT, ThemeAction.DELETE]),
		):
			with self.subTest(info=info, current=current):
				result = self._run([info], current, [info, None, None])
				self.assertEqual(expected, result[2][1])
				self.assertEqual(
					[{'apply': 'Apply', 'edit': 'Edit', 'revert': 'Revert to bundled',
					  'delete': 'Delete'}[action.value] for action in expected],
					result[9][1]
				)
				self.assertEqual(
					[{'item': 0}, {}, {'item': 0}], result[3]
				)

	def test_revert_active_override_no_and_yes_update_inventory(self):
		infos, current, shown, _, alert, set_theme, reload_panes, trash, _, _, _, _ = \
			self._run([_OVERRIDE], 'Dracula',
					  [_OVERRIDE, ThemeAction.REVERT, None], [NO])
		alert.assert_called_once()
		trash.assert_not_called()
		set_theme.assert_not_called()
		reload_panes.assert_not_called()
		self.assertEqual([_OVERRIDE], infos)
		self.assertEqual([[_OVERRIDE], [_OVERRIDE]], shown[0:1] + shown[2:3])

		infos, current, shown, _, alert, set_theme, reload_panes, trash, _, _, _, _ = \
			self._run([_OVERRIDE], 'Dracula',
					  [_OVERRIDE, ThemeAction.REVERT, None], [YES])
		trash.assert_called_once_with('Dracula.json')
		set_theme.assert_called_once_with('Dracula')
		reload_panes.assert_called_once()
		self.assertEqual([ThemeInfo('Dracula', None, True)], infos)
		self.assertEqual(infos, shown[-1])

	def test_delete_active_user_theme_no_and_yes_update_inventory(self):
		infos, _, _, _, _, set_theme, reload_panes, trash, _, _, _, _ = self._run(
			[_USER], 'Mine', [_USER, ThemeAction.DELETE, None], [NO]
		)
		trash.assert_not_called()
		set_theme.assert_not_called()
		reload_panes.assert_not_called()
		self.assertEqual([_USER], infos)

		infos, _, shown, _, _, set_theme, reload_panes, trash, _, _, _, _ = self._run(
			[_USER], 'Mine', [_USER, ThemeAction.DELETE, None], [YES]
		)
		trash.assert_called_once_with('Mine.json')
		set_theme.assert_called_once_with('Monokai')
		reload_panes.assert_called_once()
		self.assertEqual([], infos)
		self.assertEqual([], shown[-1])

	def test_non_current_revert_and_delete_leave_active_theme_untouched(self):
		for info, action in (
			(_OVERRIDE, ThemeAction.REVERT), (_USER, ThemeAction.DELETE)
		):
			with self.subTest(action=action):
				result = self._run(
					[info, _BUILT_IN], 'Monokai',
					[info, action, None], [YES]
				)
				self.assertEqual('Monokai', result[1][0])
				result[5].assert_not_called()
				result[6].assert_not_called()
				result[7].assert_called_once_with(info.user_file)

	def test_escape_returns_to_selected_theme_then_escape_closes(self):
		result = self._run(
			[_BUNDLED, _USER], 'Bundled', [_USER, None, None]
		)
		self.assertEqual([{'item': 0}, {}, {'item': 1}], result[3])
		result[5].assert_not_called()
		result[7].assert_not_called()

	def test_trash_error_alerts_and_returns_to_theme_list(self):
		result = self._run(
			[_OVERRIDE], 'Dracula',
			[_OVERRIDE, ThemeAction.REVERT, None], [YES], OSError('denied')
		)
		self.assertEqual(2, result[4].call_count)
		self.assertIn('denied', result[4].call_args.args[0])
		self.assertEqual('Dracula', result[1][0])
		self.assertEqual([_OVERRIDE], result[0])
		result[5].assert_not_called()
		result[6].assert_not_called()

	def test_apply_and_edit_dispatch_and_close(self):
		for action in (ThemeAction.APPLY, ThemeAction.EDIT):
			with self.subTest(action=action):
				result = self._run([_USER], 'Monokai', [_USER, action])
				if action is ThemeAction.APPLY:
					result[5].assert_called_once_with('Mine')
					result[6].assert_called_once()
					result[8].assert_not_called()
				else:
					result[5].assert_not_called()
					result[6].assert_not_called()
					result[8].assert_called_once_with(
						result[10], 'Mine', 'theme.json'
					)
					result[11].assert_called_once_with('Mine')
