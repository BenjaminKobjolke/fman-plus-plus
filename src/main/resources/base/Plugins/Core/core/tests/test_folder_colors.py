from unittest import TestCase
from unittest.mock import patch

from core.folder_colors import (
	COLOR_TOKENS, FOLDER_COLORS_SETTING, load_colors, make_colorer, set_colors
)
from core.settings import SETTINGS_FILE
from fman.impl.themes import FOLDER_COLOR_TOKENS, FOLDER_RED_FG


_RED = 'file:///C:/projects/red'
_BLUE = 'file:///C:/projects/blue'


class LoadColorsTest(TestCase):
	@patch('core.folder_colors.get_setting', return_value={})
	def test_missing_setting_is_empty(self, get_setting):
		self.assertEqual({}, load_colors())
		get_setting.assert_called_once_with(
			SETTINGS_FILE, FOLDER_COLORS_SETTING, {}
		)

	@patch('core.folder_colors.get_setting', return_value=['red'])
	def test_non_dict_setting_is_empty(self, get_setting):
		self.assertEqual({}, load_colors())

	@patch('core.folder_colors.get_setting', return_value={
		_RED: 'red', _BLUE: 'pink', 'file:///x': 1,
		'file:///bad-list': ['blue'], 'file:///bad-object': {'color': 'blue'},
	})
	def test_unknown_colors_are_dropped(self, get_setting):
		self.assertEqual({_RED: 'red'}, load_colors())


class MakeColorerTest(TestCase):
	def test_color_names_map_to_folder_tokens_in_order(self):
		self.assertEqual(FOLDER_COLOR_TOKENS, tuple(COLOR_TOKENS.values()))

	def test_empty_map_gives_no_colorer(self):
		self.assertIsNone(make_colorer({}))

	def test_colored_folder_gets_its_token(self):
		colorer = make_colorer({_RED: 'red'})
		self.assertEqual(FOLDER_RED_FG, colorer(_RED))
		self.assertIsNone(colorer(_BLUE))


class SetColorsTest(TestCase):
	@patch('core.folder_colors.save_setting')
	@patch('core.folder_colors.get_setting', return_value={_RED: 'red'})
	def test_sets_every_url(self, get_setting, save_setting):
		set_colors([_RED, _BLUE], 'blue')
		save_setting.assert_called_once_with(
			SETTINGS_FILE, FOLDER_COLORS_SETTING, {_RED: 'blue', _BLUE: 'blue'}
		)

	@patch('core.folder_colors.save_setting')
	@patch('core.folder_colors.get_setting', return_value={
		_RED: 'red', _BLUE: 'blue'
	})
	def test_none_removes_urls(self, get_setting, save_setting):
		set_colors([_RED], None)
		save_setting.assert_called_once_with(
			SETTINGS_FILE, FOLDER_COLORS_SETTING, {_BLUE: 'blue'}
		)

	@patch('core.folder_colors.save_setting')
	@patch('core.folder_colors.get_setting', return_value={
		_RED: 'red', _RED + '/report.txt': 'blue',
	})
	def test_clearing_directory_keeps_explicit_descendant_label(self, _, save_setting):
		set_colors([_RED], None)
		save_setting.assert_called_once_with(
			SETTINGS_FILE, FOLDER_COLORS_SETTING, {_RED + '/report.txt': 'blue'}
		)

	@patch('core.folder_colors.save_setting')
	@patch('core.folder_colors.get_setting', return_value={_RED: 'red'})
	def test_empty_map_clears_the_key(self, get_setting, save_setting):
		set_colors([_RED], None)
		save_setting.assert_called_once_with(
			SETTINGS_FILE, FOLDER_COLORS_SETTING, None
		)
