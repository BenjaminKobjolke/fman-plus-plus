from fbs_runtime.platform import is_mac
from fman import DirectoryPane
from fman.impl.plugins.command_registry import PaneCommandRegistry, \
	ApplicationCommandRegistry
from fman.impl.plugins.context_menu import sanitize_context_menu, \
	ContextMenuProvider
from fman.impl.plugins.key_bindings import KeyBindings
from unittest import TestCase
from unittest.mock import Mock, patch

def _shown(other, mac):
	# Mac menus show modifiers as symbols, as in its native menus.
	return mac if is_mac() else other

class GetContextMenuTest(TestCase):
	def test_group_with_only_its_marker_does_not_hide_flat_items(self):
		self._app_cmd_registry.register_command('open', lambda *_: None)
		errors = self._cm.load([
			{'command': 'open', 'caption': 'Open'},
			{'caption': '-', 'id': 'empty'},
			{'caption': 'Broken', 'children': {}}
		], 'Menu.json', self._cm.FOLDER_CONTEXT)
		self.assertEqual(1, len(errors))
		flat, = self._cm.get_context_menu(self._pane)
		self.assertEqual('Open', flat[0])

	def test_nested_leaf_preserves_arguments_shortcut_and_clicked_item(self):
		clicked = 'file://C:/item'
		commands = Mock(spec=PaneCommandRegistry)
		commands.get_commands.return_value = {'paint', 'shortcut'}
		commands.is_command_visible.side_effect = (
			lambda name, *_: name == 'paint'
		)
		pane = Mock(spec=DirectoryPane)
		pane.get_commands.return_value = {'paint', 'shortcut'}
		pane.get_command_aliases.return_value = ['Paint']
		menu = ContextMenuProvider(
			commands, self._app_cmd_registry, self._key_bindings
		)
		self._key_bindings.register_command('shortcut')
		self._key_bindings.load([{'keys': ['F8'], 'command': 'shortcut'}])
		errors = menu.load([{
			'caption': 'Colour',
			'children': [
				{'caption': 'Hidden', 'children': [{'command': 'shortcut'}]},
				{'caption': '-', 'id': 'first'},
				{'caption': 'Choices', 'children': [{
					'command': 'paint', 'args': {'colour': 'red'},
					'shortcut_command': 'shortcut'
				}]},
				{'caption': '-'}
			]
		}], 'Menu.json', menu.FILE_CONTEXT)
		self.assertEqual([], errors)
		outer, = menu.get_context_menu(pane, clicked)
		self.assertEqual('Colour', outer.caption)
		inner, = outer.children
		self.assertEqual('Choices', inner.caption)
		(caption, shortcut, callback), = inner.children
		self.assertEqual(('Paint', 'F8'), (caption, shortcut))
		callback()
		commands.execute_command.assert_called_once_with(
			'paint', {'colour': 'red'}, pane, clicked
		)

	def test_nested_separators_and_empty_groups_follow_visibility(self):
		pane = Mock(spec=DirectoryPane)
		commands = Mock(spec=PaneCommandRegistry)
		commands.get_commands.return_value = {'hide'}
		commands.is_command_visible.return_value = False
		pane.get_commands.return_value = {'hide'}
		self._app_cmd_registry.register_command('keep', lambda *_: None)
		menu = ContextMenuProvider(
			commands, self._app_cmd_registry, self._key_bindings
		)
		menu.load([
			{'command': 'keep', 'caption': 'Flat'},
			{'id': 'hidden', 'caption': 'Hidden', 'children': [
				{'caption': '-'}, {'command': 'hide'}
			]},
			{'id': 'shown', 'caption': 'Shown', 'children': [
				{'command': 'keep', 'caption': 'First'},
				{'caption': '-'}, {'command': 'hide'}, {'caption': '-'},
				{'command': 'keep', 'caption': 'Second'}
			]}
		], 'Menu.json', menu.FOLDER_CONTEXT)
		flat, separator, branch = menu.get_context_menu(pane)
		self.assertEqual('Flat', flat[0])
		self.assertEqual(('-', '', None), separator)
		self.assertEqual('Shown', branch.caption)
		self.assertEqual(
			['First', '-', 'Second'], [child[0] for child in branch.children]
		)

	def test_submenu_keeps_group_order_and_unloads_after_child_validation(self):
		self._app_cmd_registry.register_command('open', lambda *_: None)
		base = [
			{'command': 'open', 'caption': 'First', 'id': 'first'},
			{'command': 'open', 'caption': 'Last', 'id': 'last'}
		]
		addition = [{
			'caption': 'More', 'id': 'last',
			'children': [{'command': 'missing'}, {'command': 'open'}]
		}]
		context = self._cm.FILE_CONTEXT
		self._cm.load(base, 'Base.json', context)
		errors = self._cm.load(addition, 'Plugin.json', context)
		self.assertEqual(1, len(errors))
		first, separator, last, branch = self._cm.get_context_menu(
			self._pane, 'file://C:/item'
		)
		self.assertEqual(('First', '-', 'Last'), (first[0], separator[0], last[0]))
		self.assertEqual('More', branch.caption)
		self.assertEqual(
			[{'command': 'missing'}, {'command': 'open'}],
			addition[0]['children']
		)
		self._cm.unload(addition, 'Plugin.json', context)
		self.assertEqual(
			['First', '-', 'Last'],
			[entry[0] for entry in self._cm.get_context_menu(
				self._pane, 'file://C:/item'
			)]
		)

	def test_shortcut_source_keeps_callback_and_prefers_direct_binding(self):
		for cmd in ('single', 'multiple'):
			self._app_cmd_registry.register_command(cmd, lambda *_, **__: None)
			self._key_bindings.register_command(cmd)
		self._cm.load(
			[{
				'command': 'single', 'caption': 'Copy file path',
				'shortcut_command': 'multiple'
			}], '', self._cm.FILE_CONTEXT
		)
		cases = [
			([{'keys': ['F11'], 'command': 'multiple'}], 'F11'),
			([{'keys': ['Ctrl+F11'], 'command': 'multiple'}],
				_shown('Ctrl+F11', '⌃F11')),
			([], ''),
			([
				{'keys': ['F11'], 'command': 'multiple'},
				{'keys': ['Alt+F11'], 'command': 'single'}
			], _shown('Alt+F11', '⌥F11'))
		]
		for bindings, expected_shortcut in cases:
			with self.subTest(bindings=bindings):
				self._key_bindings.load(bindings)
				try:
					with patch.object(
						self._app_cmd_registry, 'execute_command'
					) as execute_command:
						entry, = self._cm.get_context_menu(
							self._pane, 'file://C:/item'
						)
						caption, shortcut, callback = entry
						self.assertEqual('Copy file path', caption)
						self.assertEqual(expected_shortcut, shortcut)
						callback()
					execute_command.assert_called_once_with('single', {})
				finally:
					self._key_bindings.unload(bindings)

	def test_id_handling(self):
		for cmd in ('about', 'delete', 'open', 'copy', 'rename'):
			self._app_cmd_registry.register_command(cmd, lambda *_, **__: None)
		self._cm.load(
			[
				{ 'command': 'about', 'caption': 'About' },
				{ 'caption': '-', 'id': 'file_operations' },
				{ 'command': 'delete', 'caption': 'Delete' },
				{ 'caption': '-', 'id': 'open' },
				{ 'command': 'open', 'caption': 'Open' },
				{ 'caption': '-', 'id': 'clipboard' },
				{ 'command': 'copy', 'caption': 'Copy' },
				{'caption': '-', 'id': 'file_operations'},
				{'command': 'rename', 'caption': 'Rename'}
			], '', self._cm.FOLDER_CONTEXT
		)
		self.assertEqual(
			['About', '-', 'Open', '-', 'Copy', '-', 'Rename', 'Delete'],
			[entry[0] for entry in self._cm.get_context_menu(self._pane)]
		)
	def setUp(self):
		super().setUp()
		self._pane_cmd_registry = PaneCommandRegistry(None, None)
		self._app_cmd_registry = ApplicationCommandRegistry(None, None, None)
		self._key_bindings = KeyBindings()
		self._cm = ContextMenuProvider(
			self._pane_cmd_registry, self._app_cmd_registry, self._key_bindings
		)
		self._pane = DirectoryPane(None, None, self._pane_cmd_registry)

class SanitizeContextMenuTest(TestCase):
	def test_submenu_requires_caption_and_cannot_specify_leaf_fields(self):
		for fields in (
			{}, {'caption': ''}, {'caption': '-'}, {'caption': 12},
			{'caption': 'More', 'command': 'open'},
			{'caption': 'More', 'command': None},
			{'caption': 'More', 'args': {}},
			{'caption': 'More', 'shortcut_command': 'open'}
		):
			with self.subTest(fields=fields):
				result, errors = self._sanitize_context_menu(
					[{**fields, 'children': [{'command': 'open'}]}], ['open']
				)
				self.assertEqual([], result)
				self.assertEqual(1, len(errors))

	def test_submenu_validates_children_recursively(self):
		leaf = {'command': 'open'}
		valid = {'caption': 'More', 'children': [
			{'caption': 'Nested', 'children': [leaf]}
		]}
		data = [
			{'caption': 'Bad list', 'children': {}},
			{'caption': 'Bad group', 'id': [], 'children': [leaf]},
			{'caption': 'More', 'children': [
				{'caption': 'Nested', 'children': [
					{'command': ['open']}, {'command': 'missing'},
					{'command': 'open', 'args': []},
					{'command': 'open', 'caption': 12}, leaf
				]}
			]}
		]
		result, errors = self._sanitize_context_menu(data, ['open'])
		self.assertEqual([valid], result)
		self.assertEqual(6, len(errors))

	def test_submenu_depth_and_entry_count_are_bounded(self):
		from fman.impl.context_menu_entries import MAX_MENU_DEPTH, MAX_MENU_ENTRIES

		leaf = {'command': 'open'}
		branch = leaf
		for _ in range(MAX_MENU_DEPTH):
			branch = {'caption': 'More', 'children': [branch]}
		self.assertEqual(([branch], []), self._sanitize_context_menu(
			[branch], ['open']
		))
		result, errors = self._sanitize_context_menu(
			[{'caption': 'Too deep', 'children': [branch]}], ['open']
		)
		for _ in range(MAX_MENU_DEPTH):
			level, = result
			result = level['children']
		self.assertEqual([], result)
		self.assertEqual(1, len(errors))
		self.assertIn('depth', errors[0])
		result, errors = self._sanitize_context_menu(
			[{'caption': 'Too many', 'children': [leaf] * MAX_MENU_ENTRIES}],
			['open']
		)
		self.assertEqual(MAX_MENU_ENTRIES - 1, len(result[0]['children']))
		self.assertEqual(1, len(errors))
		self.assertIn('entries', errors[0])

	def test_shortcut_source_must_name_available_command(self):
		for shortcut_command in (None, '', [], {}, 'missing'):
			with self.subTest(shortcut_command=shortcut_command):
				result, errors = self._sanitize_context_menu(
					[{
						'command': 'single',
						'shortcut_command': shortcut_command
					}], ['single', 'multiple']
				)
				self.assertEqual([], result)
				self.assertEqual(1, len(errors))
				self.assertIn('"shortcut_command"', errors[0])
		result, errors = self._sanitize_context_menu(
			[{'command': 'single', 'shortcut_command': 'multiple'}],
			['single', 'multiple']
		)
		self.assertEqual(
			[{'command': 'single', 'shortcut_command': 'multiple'}], result
		)
		self.assertEqual([], errors)

	def test_non_list(self):
		self.assertEqual(
			([], [
				'Error: Context Menu.json should be a list [...], not {...}.'
			]), self._sanitize_context_menu({})
		)
	def test_entry_non_dict(self):
		self.assertEqual(
			([], [
				'Error in Context Menu.json: Element [] should be a dict '
				'{...}, not [...].'
			]), self._sanitize_context_menu([[]])
		)
	def test_no_command_no_caption(self):
		self.assertEqual(
			([], [
				'Error in Context Menu.json: Element {} should specify at '
				'least a "command" or a "caption".'
			]), self._sanitize_context_menu([{}])
		)
	def test_arg_non_dict(self):
		self.assertEqual(
			([], [
				'Error in Context Menu.json: "args" must be a dict {...}, not '
				'[...].'
			]), self._sanitize_context_menu(
				[{'command': 'foo', 'args': []}], ['foo']
			)
		)
	def test_separator_with_command(self):
		result = self._sanitize_context_menu(
			[{'caption': '-', 'command': 'foo'}], ['foo']
		)
		self.assertEqual([], result[0])
		self.assertIsInstance(result[1], list)
		self.assertEqual(1, len(result[1]))
		actual_error, = result[1]
		elt_reprs = {
			'{"caption": "-", "command": "foo"}',
			'{"command": "foo", "caption": "-"}'
		}
		possible_errors = {
			'Error in Context Menu.json, element %s: "command" '
			'cannot be used when the caption is "-".' % r
			for r in elt_reprs
		}
		self.assertIn(actual_error, possible_errors)
	def test_no_command(self):
		self.assertEqual(
			([], [
				'Error in Context Menu.json, element {"caption": "Hello"}: '
				'Unless the caption is "-", you must specify a "command".'
			]), self._sanitize_context_menu([{'caption': 'Hello'}])
		)
	def test_nonexistent_command(self):
		self.assertEqual(
			([], [
				'Error in Context Menu.json: Command "foo" referenced in '
				'element {"command": "foo"} does not exist.'
			]), self._sanitize_context_menu([{'command': 'foo'}])
		)
	def test_valid(self):
		data = [
			{ 'command': 'cut' },
			{ 'command': 'copy_to_clipboard', 'caption': 'cut' },
			{ 'caption': '-' },
			{ 'command': 'paste' }
		]
		self.assertEqual(
			(data, []),
			self._sanitize_context_menu(
				data, ['cut', 'copy_to_clipboard', 'paste']
			)
		)
	def _sanitize_context_menu(self, cm, available_commands=None):
		if available_commands is None:
			available_commands = []
		return sanitize_context_menu(
			cm, 'Context Menu.json', available_commands
		)
