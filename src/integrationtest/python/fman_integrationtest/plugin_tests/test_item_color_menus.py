"""Exercise Core's shipped item menus and persistent labels in an isolated profile."""
import json
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import core
from core.folder_colors import COLOR_TOKENS, NO_COLOR, load_colors
from core.settings import SETTINGS_FILE, load_user_json
from fman import PLATFORM, YES, DirectoryPane, Window
from fman.impl.plugins.command_registry import (
	ApplicationCommandRegistry, PaneCommandRegistry
)
from fman.impl.plugins.config import Config
from fman.impl.plugins.context_menu import ContextMenuProvider
from fman.impl.plugins.key_bindings import KeyBindings
from fman.impl.plugins.mother_fs import MotherFileSystem
from fman.impl.plugins.plugin import ExternalPlugin
from fman.impl.view import FileListView, Menu
from fman.impl.viewers import ViewerRegistry
from fman.url import as_url
from fman_integrationtest.impl.plugins import StubCommandCallback
from fman_unittest.impl.plugins import StubErrorHandler
from fman_unittest.impl.view.selection_test import SelectionModel
from PyQt5.QtCore import QPoint
from PyQt5.QtGui import QContextMenuEvent
from PyQt5.QtWidgets import QApplication


_CORE = Path(core.__file__).resolve().parents[1]
_KEY = 'manual_color_menu_style'
_COMMAND_CAPTIONS = ['Set colour...', 'Clear colour']
_SUBMENU_CAPTION = 'Colour'
_SUBMENU_CHOICES = {name.title(): name for name in COLOR_TOKENS}
_SUBMENU_CHOICES['Clear colour'] = NO_COLOR


class ItemColorMenusTest(TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self) -> None:
		folder = Path(self.enterContext(TemporaryDirectory()))
		self.profile = folder / 'profile'
		self.profile.mkdir()
		file = folder / 'review.txt'
		file.write_text('review', encoding='utf-8')
		directory = folder / 'labelled-folder'
		directory.mkdir()
		descendant = directory / 'child.txt'
		descendant.touch()
		self.directory_url = as_url(str(directory))
		self.file_url = as_url(str(file))
		self.descendant_url = as_url(str(descendant))

		config = self._reopen_profile()
		self.enterContext(patch('fman._get_plugin_support', return_value=config))
		self.errors = StubErrorHandler()
		callback = StubCommandCallback()
		pane_commands = PaneCommandRegistry(self.errors, callback)
		window = Window(None, pane_commands)
		app_commands = ApplicationCommandRegistry(window, self.errors, callback)
		bindings = KeyBindings()
		mother_fs = MotherFileSystem(None)
		self.enterContext(patch('fman.fs._get_mother_fs', return_value=mother_fs))
		self.provider = ContextMenuProvider(pane_commands, app_commands, bindings)
		plugin = ExternalPlugin(
			str(_CORE), config, None, None, self.provider, self.errors,
			app_commands, pane_commands, bindings, mother_fs,
			ViewerRegistry(), window
		)
		# Use the already imported Core package so this test does not reload modules
		# used by other tests. The loader still registers the exported commands.
		with patch.object(plugin, '_load_packages', return_value=(core,)):
			plugin._load_classes()
		plugin._load_context_menu()
		self.assertEqual([], self.errors.error_messages)

		self.view = FileListView(None, self._get_menu)
		self.addCleanup(self.view.deleteLater)
		model = SelectionModel()
		model.setRowCount(3)
		model.urls = [self.file_url, self.directory_url, self.descendant_url]
		self.view.setModel(model)
		self.pane = DirectoryPane(window, self.view, pane_commands)
		self.enterContext(
			patch.object(self.pane, 'get_mounted_widget', return_value=None)
		)
		self.enterContext(
			patch.object(self.pane, 'get_path', return_value=as_url(str(folder)))
		)
		self.painted = self.enterContext(patch.object(self.pane, 'set_file_coloring'))
		window._panes.append(self.pane)
		# Complete the command while the menu's temporary selection is active.
		self.enterContext(patch.object(
			pane_commands, '_run_outside_main_thread',
			side_effect=lambda run, args: run(*args)
		))

	def test_picker_targets_directory_then_submenu_labels_both_items(self) -> None:
		self.view.select([self.file_url])
		with patch(
			'core.commands.folder_colors.show_quicksearch', return_value=('red', 'red')
		):
			self._open(QContextMenuEvent.Mouse, 1, _COMMAND_CAPTIONS, 'Set colour...')
		self.assertEqual({self.directory_url: 'red'}, load_colors())

		self._choose_layout('submenu')
		self.view.select([self.file_url, self.directory_url])
		self._open(QContextMenuEvent.Keyboard, 2, ['Colour'], ('Colour', 'Blue'))
		self.assertEqual(
			{self.file_url: 'blue', self.directory_url: 'blue'}, load_colors()
		)
		colorer = self.painted.call_args.args[0]
		self.assertEqual(colorer(self.directory_url), colorer(self.file_url))
		self.assertIsNotNone(colorer(self.file_url))
		reopened = self._reopen_profile()
		self.assertEqual('submenu', reopened.load_json(SETTINGS_FILE)[_KEY])
		with patch('fman._get_plugin_support', return_value=reopened):
			self.assertEqual(
				{self.file_url: 'blue', self.directory_url: 'blue'}, load_colors()
			)

	def test_clear_keeps_descendant_and_background_has_no_colour_actions(self) -> None:
		self._choose_layout('submenu')
		self._open(QContextMenuEvent.Mouse, 2, ['Colour'], ('Colour', 'Red'))
		self._open(QContextMenuEvent.Mouse, 1, ['Colour'], ('Colour', 'Purple'))
		self._open(QContextMenuEvent.Mouse, 1, ['Colour'], ('Colour', 'Clear colour'))
		self.assertEqual({self.descendant_url: 'red'}, load_colors())
		# The background menu also asks whether Paste is available.
		with patch.object(core.Paste, 'is_visible', return_value=False):
			self._open(QContextMenuEvent.Mouse, -1, [])
		self._choose_layout('commands')
		self._open(QContextMenuEvent.Mouse, 2, _COMMAND_CAPTIONS, 'Clear colour')
		self.assertEqual({}, load_colors())

	def test_reset_reopens_in_default_layout(self) -> None:
		self._choose_layout('submenu')
		reset_module = 'core.commands.reset_settings.'
		with (
			patch(reset_module + 'load_user_json', side_effect=partial(
				load_user_json, settings_dir=str(self.profile)
			)),
			patch(reset_module + 'show_quicksearch', return_value=('', _KEY)),
			patch(reset_module + 'show_alert', return_value=YES),
			patch(reset_module + 'show_status_message')
		):
			self.pane.run_command('reset_core_settings')
		self._open(QContextMenuEvent.Mouse, 0, _COMMAND_CAPTIONS)
		reopened = self._reopen_profile()
		self.assertEqual('commands', reopened.load_json(SETTINGS_FILE)[_KEY])

	def test_colour_group_is_identical_before_archive_commands(self) -> None:
		groups = []
		for platform in ('Windows', 'Linux', 'Mac'):
			with self.subTest(platform=platform):
				path = _CORE / ('File Context Menu (%s).json' % platform)
				entries = json.loads(path.read_text(encoding='utf-8'))
				groups_by_id = {
					entry['id']: index for index, entry in enumerate(entries)
					if 'id' in entry
				}
				start = groups_by_id['colour']
				end = groups_by_id['archive']
				self.assertLess(groups_by_id['file_operations'], start)
				self.assertLess(start, end)
				group = entries[start:end]
				submenu = next(
					entry for entry in group
					if entry.get('caption') == _SUBMENU_CAPTION
				)
				self.assertEqual(
					list(_SUBMENU_CHOICES.items()),
					[
						(child['caption'], child['args']['color'])
						for child in submenu['children']
					]
				)
				groups.append(group)
		if groups:
			self.assertEqual([groups[0]] * 3, groups)

	def _reopen_profile(self) -> Config:
		config = Config(PLATFORM)
		config.add_dir(str(_CORE))
		config.add_dir(str(self.profile))
		return config

	def _get_menu(self, _event, clicked, *_):
		return self.provider.get_context_menu(self.pane, clicked)

	def _choose_layout(self, layout: str) -> None:
		with patch(
			'core.commands.item_colors.show_quicksearch', return_value=('', layout)
		):
			self.pane.run_command('choose_color_menu_style')
		self.assertEqual([], self.errors.error_messages)

	def _open(self, reason, row, expected, target=None) -> None:
		def open_menu(menu: Menu, _) -> None:
			colour_actions = [
				action for action in menu.actions()
				if action.text() in (*_COMMAND_CAPTIONS, _SUBMENU_CAPTION)
			]
			self.assertEqual(expected, [action.text() for action in colour_actions])
			actions = {action.text(): action for action in colour_actions}
			if _SUBMENU_CAPTION in actions:
				submenu = actions[_SUBMENU_CAPTION].menu()
				self.assertEqual(
					list(_SUBMENU_CHOICES),
					[action.text() for action in submenu.actions()]
				)
			if isinstance(target, tuple):
				parent, caption = target
				action = next(
					action for action in actions[parent].menu().actions()
					if action.text() == caption
				)
				action.trigger()
			elif target is not None:
				actions[target].trigger()

		with patch.object(Menu, 'exec', open_menu):
			index = self.view.model().index(row, 0)
			self.view.show_context_menu(QContextMenuEvent(reason, QPoint()), index, 0)
		self.assertEqual([], self.errors.error_messages)
