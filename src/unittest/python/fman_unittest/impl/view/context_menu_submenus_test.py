"""Exercise configured menus through a real file list and offscreen Qt."""

from fman import DirectoryPane
from fman.impl.plugins.command_registry import ApplicationCommandRegistry, \
	PaneCommandRegistry
from fman.impl.plugins.context_menu import ContextMenuProvider
from fman.impl.plugins.key_bindings import KeyBindings
from fman.impl.system_context_menu.models import MenuSource, Modifiers, \
	ShellTarget, TargetKind
from fman.impl.system_context_menu.presentation import create_presentation
from fman.impl.view import FileListView, Menu
from fman_unittest.impl.view.selection_test import SelectionModel
from PyQt5.QtCore import QPoint
from PyQt5.QtGui import QContextMenuEvent
from PyQt5.QtWidgets import QApplication
from unittest import TestCase
from unittest.mock import patch


class ContextMenuSubmenusTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		pane_commands = PaneCommandRegistry(None, None)
		self.app_commands = ApplicationCommandRegistry(None, None, None)
		self.app_commands.register_command('paint', lambda *_: None)
		bindings = KeyBindings()
		bindings.register_command('paint')
		bindings.load([{'command': 'paint', 'keys': ['F8']}])
		self.provider = ContextMenuProvider(
			pane_commands, self.app_commands, bindings
		)
		self.pane = DirectoryPane(None, None, pane_commands)
		self.view = FileListView(None, self._get_menu)
		self.view.setModel(SelectionModel())
		self.addCleanup(self.view.deleteLater)

	def test_mouse_and_keyboard_keep_their_selection_when_a_leaf_runs(self):
		self._load_menu()

		def open_menu(menu, _):
			flat, separator, branch = menu.actions()
			self.assertEqual('Flat', flat.text())
			self.assertTrue(separator.isSeparator())
			self.assertEqual('Colour', branch.text())
			nested, = branch.menu().actions()
			self.assertEqual('Choices', nested.text())
			red, separator, green = nested.menu().actions()
			self.assertEqual(('Red', 'Green'), (red.text(), green.text()))
			self.assertEqual('F8', green.shortcut().toString())
			self.assertTrue(separator.isSeparator())
			green.trigger()

		calls = []
		def execute(command, args):
			calls.append((command, args, self.view.get_selected_files()))

		with patch.object(Menu, 'exec', open_menu), \
				patch.object(self.app_commands, 'execute_command', execute):
			self.view.select(['first', 'third'])
			self._open(QContextMenuEvent.Mouse)
			self.assertEqual([], self.view.get_selected_files())
			self.view.select(['first', 'third'])
			self._open(QContextMenuEvent.Keyboard)
			self.assertEqual(['first', 'third'], self.view.get_selected_files())

		self.assertEqual([
			('paint', {'colour': 'green'}, ['second']),
			('paint', {'colour': 'green'}, ['first', 'third'])
		], calls)

	def test_flat_menu_still_runs_its_action(self):
		self.provider.load(
			[{'command': 'paint', 'caption': 'Flat'}], 'Menu.json',
			self.provider.FILE_CONTEXT
		)

		def open_menu(menu, _):
			action, = menu.actions()
			self.assertEqual('Flat', action.text())
			self.assertEqual('F8', action.shortcut().toString())
			self.assertIsNone(action.menu())
			action.trigger()

		with patch.object(Menu, 'exec', open_menu), \
				patch.object(self.app_commands, 'execute_command') as execute:
			self._open(QContextMenuEvent.Mouse)
		execute.assert_called_once_with('paint', {})

	def test_configured_submenu_reaches_the_helper_with_the_original_command(self):
		self._load_menu()
		directory = 'file://C:/dir'
		source = MenuSource(directory, (), None, None, False, (0, 0), Modifiers.NONE)
		with patch.object(self.app_commands, 'execute_command') as execute, patch(
			'fman.impl.system_context_menu.presentation.resolve_target',
			return_value=ShellTarget(TargetKind.BACKGROUND, ('C:\\dir',))
		):
			entries = tuple(self._get_menu(None, directory + '/item'))
			presentation = create_presentation(entries, source)
		self.assertEqual(entries, presentation.entries)
		flat, separator, branch = presentation.request.entries
		self.assertEqual('Flat', flat.caption)
		self.assertIsNone(separator.action_id)
		nested, = branch.children
		red, separator, green = nested.children
		self.assertEqual(('Colour', 'Choices'), (branch.caption, nested.caption))
		self.assertEqual(('Red', 'Green'), (red.caption, green.caption))
		self.assertIsNone(separator.action_id)
		presentation.callback_for(green.action_id)()
		execute.assert_called_once_with('paint', {'colour': 'green'})

	def _load_menu(self):
		self.provider.load([
			{'command': 'paint', 'caption': 'Flat', 'id': 'flat'},
			{'caption': 'Colour', 'id': 'colour', 'children': [
				{'caption': 'Choices', 'children': [
					{'command': 'paint', 'caption': 'Red', 'args': {'colour': 'red'}},
					{'caption': '-'},
					{'command': 'paint', 'caption': 'Green',
					 'args': {'colour': 'green'}}
				]}
			]}
		], 'Menu.json', self.provider.FILE_CONTEXT)

	def _get_menu(self, _event, clicked, *_):
		return self.provider.get_context_menu(self.pane, clicked)

	def _open(self, reason):
		event = QContextMenuEvent(reason, QPoint())
		self.view.show_context_menu(event, self.view.model().index(1, 0), 0)
