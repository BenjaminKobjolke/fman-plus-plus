"""Verify label commands, the layout preference and menu command visibility."""
from unittest import TestCase
from unittest.mock import call, patch

from core.color_menu_settings import get_color_menu_style
from core.commands.item_colors import (
	ApplyItemColorFromMenu, ChooseColorMenuStyle, ClearItemColor,
	ClearItemColorFromMenu, SetItemColor, SetItemColorFromMenu
)
from core.folder_colors import NO_COLOR
from core.settings import SETTINGS_FILE
from core.tests.commands import FakePane, FakeWindow


_FOLDER = 'file:///projects/folder'
_FILE = 'file:///projects/report.txt'
_COMMANDS = 'core.commands.item_colors.'
_FOLDER_COMMANDS = 'core.commands.folder_colors.'
_MENU_SETTING = 'manual_color_menu_style'


class _Pane(FakePane):
	def __init__(self, selection: tuple[str, ...] = (), cursor: str | None = None):
		other_pane = FakePane()
		super().__init__(FakeWindow([other_pane, self]), cursor)
		self.selection = list(selection)

	def get_selected_files(self) -> list[str]:
		return self.selection


class ItemColorsTest(TestCase):
	def setUp(self) -> None:
		self.picker = self.enterContext(patch(_FOLDER_COMMANDS + 'show_quicksearch'))
		self.status = self.enterContext(patch(_COMMANDS + 'show_status_message'))
		self.store = self.enterContext(patch(_FOLDER_COMMANDS + 'set_colors'))
		self.repaint = self.enterContext(patch(_FOLDER_COMMANDS + 'apply'))

	def test_picker_colors_a_mixed_selection_and_repaints_both_panes(self) -> None:
		pane = _Pane((_FILE, _FOLDER))
		self.picker.return_value = ('blue', 'blue')
		SetItemColor(pane)()
		self.store.assert_called_once_with([_FILE, _FOLDER], 'blue')
		self.assertEqual(
			[call(pane) for pane in pane.window.get_panes()],
			self.repaint.call_args_list
		)

	def test_picker_colors_the_file_under_the_cursor(self) -> None:
		self.picker.return_value = ('orange', 'orange')
		SetItemColor(_Pane(cursor=_FILE))()
		self.store.assert_called_once_with([_FILE], 'orange')

	def test_clear_targets_both_files_and_folders(self) -> None:
		ClearItemColor(_Pane((_FOLDER, _FILE)))()
		self.store.assert_called_once_with([_FOLDER, _FILE], None)
		self.picker.assert_not_called()

	def test_none_from_picker_clears_the_label(self) -> None:
		self.picker.return_value = ('none', NO_COLOR)
		SetItemColor(_Pane(cursor=_FILE))()
		self.store.assert_called_once_with([_FILE], None)

	def test_cancel_leaves_labels_and_panes_untouched(self) -> None:
		self.picker.return_value = None
		SetItemColor(_Pane(cursor=_FILE))()
		self.store.assert_not_called()
		self.repaint.assert_not_called()

	def test_no_item_leaves_labels_untouched(self) -> None:
		for command in (SetItemColor, ClearItemColor):
			command(_Pane())()
		self.picker.assert_not_called()
		self.store.assert_not_called()
		self.repaint.assert_not_called()
		self.assertEqual(2, self.status.call_count)

	def test_direct_choice_validates_the_colour_without_opening_a_picker(self) -> None:
		command = ApplyItemColorFromMenu(_Pane(cursor=_FILE))
		for invalid in ('pink', '', [], None):
			command(invalid)
		self.store.assert_not_called()
		command('purple')
		self.store.assert_called_once_with([_FILE], 'purple')
		self.picker.assert_not_called()

	def test_layout_and_selection_control_the_visible_menu_leaves(self) -> None:
		for style in ('commands', 'submenu'):
			with self.subTest(style=style), patch(
				'core.color_menu_settings.get_setting', return_value=style
			):
				file = _Pane(cursor=_FILE)
				for command, layout in (
					(SetItemColorFromMenu, 'commands'),
					(ClearItemColorFromMenu, 'commands'),
					(ApplyItemColorFromMenu, 'submenu')
				):
					self.assertEqual(style == layout, command(file).is_visible())
					self.assertFalse(command(_Pane()).is_visible())


class ColorMenuStyleTest(TestCase):
	def test_invalid_and_missing_values_use_two_commands(self) -> None:
		for value in (None, '', 'SUBMENU', 'unknown', 0, False, [], {}):
			with self.subTest(value=value), patch(
				'core.color_menu_settings.get_setting', return_value=value
			):
				self.assertEqual('commands', get_color_menu_style())

	def test_chooser_offers_both_choices_and_saves_the_selected_layout(self) -> None:
		def choose(items, **kwargs):
			self.assertEqual('Choose colour menu layout', kwargs['title'])
			self.assertEqual(
				[
					('commands', 'Set colour and Clear colour'),
					('submenu', 'Colour submenu')
				],
				[(item.value, item.title) for item in items('')]
			)
			return 'Colour submenu', 'submenu'

		with patch(_COMMANDS + 'show_quicksearch', side_effect=choose), patch(
			'core.color_menu_settings.get_setting', return_value='commands'
		), patch('core.color_menu_settings.save_setting') as save:
			ChooseColorMenuStyle(_Pane())()
		save.assert_called_once_with(SETTINGS_FILE, _MENU_SETTING, 'submenu')

	def test_cancel_or_invalid_picker_choice_leaves_preference_untouched(self) -> None:
		with patch('core.color_menu_settings.save_setting') as save, patch(
			'core.color_menu_settings.get_setting', return_value='submenu'
		), patch(_COMMANDS + 'show_quicksearch', side_effect=[None, ('', [])]):
			command = ChooseColorMenuStyle(_Pane())
			command()
			command()
		save.assert_not_called()
