from core.commands.reset_settings import NO_SETTINGS_MESSAGE, \
	ResetCoreSettings, get_setting_items
from core.setting_descriptions import SETTING_DESCRIPTIONS, \
	UNKNOWN_SETTING_DESCRIPTION
from core.settings import SETTINGS_FILE
from core.tests.commands import FakePane, FakeWindow
from fman import NO, YES
from unittest import TestCase
from unittest.mock import patch

_MODULE = 'core.commands.reset_settings.'


class GetSettingItemsTest(TestCase):
	def _items(self, stored, query=''):
		with patch(_MODULE + 'load_user_json', return_value=stored):
			return get_setting_items(query)

	def test_lists_only_the_user_keys_sorted(self):
		items = self._items({'pane_font_size': 12, 'folder_colors': {}})
		self.assertEqual(
			['folder_colors', 'pane_font_size'], [item.value for item in items]
		)

	def test_known_key_has_its_description(self):
		item, = self._items({'folder_colors': {}})
		self.assertEqual(SETTING_DESCRIPTIONS['folder_colors'], item.description)

	def test_unknown_key_has_the_fallback_description(self):
		item, = self._items({'some_plugin_key': 1})
		self.assertEqual(UNKNOWN_SETTING_DESCRIPTION, item.description)

	def test_filters_by_query(self):
		items = self._items({'pane_font_size': 12, 'folder_colors': {}}, 'fc')
		self.assertEqual(['folder_colors'], [item.value for item in items])


class ResetCoreSettingsTest(TestCase):
	def _run(self, stored, picks, answers=()):
		"""
		Runs the command against a fake user file `stored`. `picks` are the
		keys chosen in turn (None = Esc); a pick reads the then-current items.
		"""
		pane = FakePane(FakeWindow())
		pane.window._panes.extend([pane, FakePane(pane.window)])
		stored = dict(stored)
		picks = iter(picks)
		shown = []

		def quicksearch(get_items, **_kwargs):
			shown.append([item.value for item in get_items('')])
			key = next(picks)
			return None if key is None else ('', key)

		def save(_json_name, key, value):
			self.assertIsNone(value)
			stored.pop(key)

		with patch(_MODULE + 'load_user_json', side_effect=lambda *a: stored), \
				patch(_MODULE + 'show_quicksearch', side_effect=quicksearch), \
				patch(_MODULE + 'show_alert', side_effect=list(answers)) as alert, \
				patch(_MODULE + 'save_setting', side_effect=save) as saved, \
				patch(_MODULE + 'show_status_message') as status, \
				patch(_MODULE + 'apply') as apply:
			ResetCoreSettings(pane)()
		return shown, alert, saved, status, apply

	def test_yes_deletes_the_key_and_reopens(self):
		shown, alert, saved, _, apply = self._run(
			{
				'folder_colors': {
					'file:///project/folder': 'red',
					'file:///project/report.txt': 'blue',
				},
				'pane_font_size': 12,
			},
			['folder_colors', None], [YES]
		)
		saved.assert_called_once_with(SETTINGS_FILE, 'folder_colors', None)
		self.assertIn('folder_colors', alert.call_args.args[0])
		self.assertIn('files and folders', alert.call_args.args[0])
		self.assertEqual(
			[['folder_colors', 'pane_font_size'], ['pane_font_size']], shown
		)
		first, second = [call.args[0] for call in apply.call_args_list]
		self.assertIsNot(first, second)

	def test_no_keeps_the_key_and_reopens(self):
		shown, _, saved, _, _ = self._run(
			{'folder_colors': {}}, ['folder_colors', None], [NO]
		)
		saved.assert_not_called()
		self.assertEqual([['folder_colors'], ['folder_colors']], shown)

	def test_esc_ends_without_asking(self):
		shown, alert, saved, _, _ = self._run({'folder_colors': {}}, [None])
		alert.assert_not_called()
		saved.assert_not_called()
		self.assertEqual(1, len(shown))

	def test_last_key_reset_ends_with_the_empty_message(self):
		shown, _, _, status, _ = self._run(
			{'folder_colors': {}}, ['folder_colors'], [YES]
		)
		self.assertEqual(1, len(shown))
		self.assertEqual(NO_SETTINGS_MESSAGE, status.call_args_list[-1].args[0])

	def test_reset_color_menu_layout_describes_and_removes_the_override(self):
		key = 'manual_color_menu_style'
		_, alert, saved, _, _ = self._run({key: 'submenu'}, [key], [YES])
		saved.assert_called_once_with(SETTINGS_FILE, key, None)
		self.assertIn('submenu', alert.call_args.args[0])
		self.assertNotIn(UNKNOWN_SETTING_DESCRIPTION, alert.call_args.args[0])

	def test_empty_file_shows_message_and_no_picker(self):
		shown, _, _, status, _ = self._run({}, [])
		self.assertEqual([], shown)
		self.assertEqual(NO_SETTINGS_MESSAGE, status.call_args.args[0])
