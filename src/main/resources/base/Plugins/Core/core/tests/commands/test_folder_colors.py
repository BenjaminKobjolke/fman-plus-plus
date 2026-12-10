from core.commands.folder_colors import (
	NO_FOLDER_MESSAGE, ClearFolderColor, SetFolderColor, get_color_items
)
from core.folder_colors import COLOR_TOKENS, NO_COLOR
from core.tests.commands import FakePane, FakeWindow
from unittest import TestCase
from unittest.mock import patch


_FOLDER = 'file:///C:/projects/a'
_OTHER_FOLDER = 'file:///C:/projects/b'
_FILE = 'file:///C:/projects/readme.txt'
_MODULE = 'core.commands.folder_colors.'


class _Pane(FakePane):
	def __init__(self, selected=(), cursor=None):
		super().__init__(FakeWindow(), cursor)
		self.window._panes.append(self)
		self._selected = list(selected)
	def get_selected_files(self):
		return self._selected


def _is_dir(url):
	return url != _FILE


class GetColorItemsTest(TestCase):
	def test_lists_colors_then_none(self):
		self.assertEqual(
			list(COLOR_TOKENS) + [NO_COLOR],
			[item.value for item in get_color_items('')]
		)

	def test_filters_by_query(self):
		self.assertEqual(
			['purple'], [item.value for item in get_color_items('PUR')]
		)


class SetFolderColorTest(TestCase):
	def _run(self, pane, choice):
		with patch(_MODULE + 'is_dir', side_effect=_is_dir), \
				patch(_MODULE + 'show_quicksearch', return_value=choice), \
				patch(_MODULE + 'show_status_message') as status, \
				patch(_MODULE + 'set_colors') as set_colors, \
				patch(_MODULE + 'apply') as apply:
			SetFolderColor(pane)()
		return set_colors, apply, status

	def test_colors_only_the_chosen_folders(self):
		pane = _Pane(selected=[_FOLDER, _FILE, _OTHER_FOLDER])
		set_colors, apply, _ = self._run(pane, ('', 'red'))
		set_colors.assert_called_once_with([_FOLDER, _OTHER_FOLDER], 'red')
		apply.assert_called_once_with(pane)

	def test_none_clears(self):
		set_colors, _, _ = self._run(_Pane(cursor=_FOLDER), ('', NO_COLOR))
		set_colors.assert_called_once_with([_FOLDER], None)

	def test_cancel_stores_nothing(self):
		set_colors, apply, _ = self._run(_Pane(cursor=_FOLDER), None)
		set_colors.assert_not_called()
		apply.assert_not_called()

	def test_no_folder_shows_status_message(self):
		set_colors, _, status = self._run(_Pane(cursor=_FILE), ('', 'red'))
		set_colors.assert_not_called()
		self.assertEqual(NO_FOLDER_MESSAGE, status.call_args.args[0])


class ClearFolderColorTest(TestCase):
	def test_clears_the_chosen_folders(self):
		pane = _Pane(selected=[_FOLDER, _FILE])
		with patch(_MODULE + 'is_dir', side_effect=_is_dir), \
				patch(_MODULE + 'set_colors') as set_colors, \
				patch(_MODULE + 'apply') as apply:
			ClearFolderColor(pane)()
		set_colors.assert_called_once_with([_FOLDER], None)
		apply.assert_called_once_with(pane)
