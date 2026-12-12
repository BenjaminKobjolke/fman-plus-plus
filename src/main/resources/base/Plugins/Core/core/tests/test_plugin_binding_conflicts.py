from core import plugin_binding_conflicts
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import json
import os


class PluginBindingConflictsTest(TestCase):
	def test_finds_a_conflict(self):
		with _plugin({'keys': ['Space'], 'command': 'plugin_action'}) as plugin_dir:
			with patch.object(
					plugin_binding_conflicts, 'load_json',
					return_value=[{'keys': ['Space'], 'command': 'toggle_selection'}]
			), patch.object(
					plugin_binding_conflicts, 'load_user_bindings', return_value=[]
			):
				self.assertEqual(
					[plugin_binding_conflicts.BindingConflict(
						'Space', 'toggle_selection', 'plugin_action'
					)],
					plugin_binding_conflicts.find_conflicts(plugin_dir),
				)

	def test_same_command_is_not_a_conflict(self):
		self.assert_conflicts([], 'plugin_action', 'plugin_action')

	def test_unbound_shortcut_is_not_a_conflict(self):
		self.assert_conflicts([], None, 'plugin_action')

	def test_shortcut_bound_in_user_file_is_skipped(self):
		with _plugin({'keys': ['Space'], 'command': 'plugin_action'}) as plugin_dir:
			with patch.object(
					plugin_binding_conflicts, 'load_json',
					return_value=[{'keys': ['Space'], 'command': 'toggle_selection'}]
			), patch.object(
					plugin_binding_conflicts, 'load_user_bindings',
					return_value=[{'keys': ['Space'], 'command': 'custom_action'}]
			):
				self.assertEqual(
					[], plugin_binding_conflicts.find_conflicts(plugin_dir)
				)

	def test_platform_file_precedes_base_file(self):
		with TemporaryDirectory() as plugin_dir:
			_write_bindings(plugin_dir, 'Key Bindings.json', [
				{'keys': ['Space'], 'command': 'base_action'}
			])
			_write_bindings(plugin_dir, 'Key Bindings (Windows).json', [
				{'keys': ['Space'], 'command': 'platform_action'}
			])
			with patch.object(plugin_binding_conflicts, 'PLATFORM', 'Windows'), \
				patch.object(
					plugin_binding_conflicts, 'load_json',
					return_value=[{'keys': ['Space'], 'command': 'toggle_selection'}]
				), patch.object(
					plugin_binding_conflicts, 'load_user_bindings', return_value=[]
				):
				conflicts = plugin_binding_conflicts.find_conflicts(plugin_dir)
		self.assertEqual('platform_action', conflicts[0].plugin_command)

	def test_missing_or_malformed_file_counts_as_empty(self):
		for contents in (b'{', b'\xff'):
			with self.subTest(contents=contents), TemporaryDirectory() as plugin_dir:
				path = os.path.join(plugin_dir, 'Key Bindings (Windows).json')
				with open(path, 'wb') as file:
					file.write(contents)
				with patch.object(plugin_binding_conflicts, 'PLATFORM', 'Windows'), \
					patch.object(
						plugin_binding_conflicts, 'load_json', return_value=[]
					), \
					patch.object(
						plugin_binding_conflicts, 'load_user_bindings', return_value=[]
					):
					self.assertEqual(
						[], plugin_binding_conflicts.find_conflicts(plugin_dir)
					)

	def test_non_list_file_counts_as_empty(self):
		with TemporaryDirectory() as plugin_dir:
			_write_bindings(plugin_dir, 'Key Bindings.json', {'keys': ['Space']})
			with patch.object(plugin_binding_conflicts, 'load_json', return_value=[]), \
				patch.object(
					plugin_binding_conflicts, 'load_user_bindings', return_value=[]
				):
				self.assertEqual(
					[], plugin_binding_conflicts.find_conflicts(plugin_dir)
				)

	def test_keep_current_prepends_pin_bindings_to_existing_user_bindings(self):
		conflicts = [
			plugin_binding_conflicts.BindingConflict(
				'Space', 'toggle_selection', 'select'
			),
			plugin_binding_conflicts.BindingConflict('F1', 'help', 'plugin_help'),
		]
		user_bindings = [{'keys': ['Ctrl+A'], 'command': 'select_all'}]
		with patch.object(
				plugin_binding_conflicts, 'load_user_bindings',
				return_value=user_bindings
		) as load, patch.object(plugin_binding_conflicts, 'save_user_bindings') as save:
			plugin_binding_conflicts.keep_current(conflicts)
		load.assert_called_once_with(plugin_binding_conflicts.KEY_BINDINGS_FILE)
		save.assert_called_once_with(plugin_binding_conflicts.KEY_BINDINGS_FILE, [
			{'keys': ['Space'], 'command': 'toggle_selection'},
			{'keys': ['F1'], 'command': 'help'},
			user_bindings[0],
		])

	def test_keep_current_does_not_save_when_conflicts_are_empty(self):
		with patch.object(plugin_binding_conflicts, 'save_user_bindings') as save:
			plugin_binding_conflicts.keep_current([])
		save.assert_not_called()

	def test_review_with_no_conflicts_does_not_show_dialog(self):
		with patch.object(
				plugin_binding_conflicts, 'find_conflicts', return_value=[]
		), patch.object(
				plugin_binding_conflicts, 'show_plugin_binding_conflict_dialog'
		) as show_dialog:
			self.assertTrue(plugin_binding_conflicts.review_plugin_bindings('/plugin'))
		show_dialog.assert_not_called()

	def test_review_cancel_returns_false(self):
		with patch.object(
				plugin_binding_conflicts, 'find_conflicts', return_value=[_conflict()]
		), patch.object(
				plugin_binding_conflicts,
				'show_plugin_binding_conflict_dialog', return_value=None
		) as show_dialog:
			self.assertFalse(plugin_binding_conflicts.review_plugin_bindings('/plugin'))
		show_dialog.assert_called_once_with('plugin', [_conflict()])

	def test_review_accept_keeps_unticked_conflicts(self):
		refused = [_conflict()]
		with patch.object(
				plugin_binding_conflicts, 'find_conflicts', return_value=refused
		), patch.object(
				plugin_binding_conflicts,
				'show_plugin_binding_conflict_dialog', return_value=refused
		) as show_dialog, patch.object(
				plugin_binding_conflicts, 'keep_current'
		) as keep:
			self.assertTrue(plugin_binding_conflicts.review_plugin_bindings('/plugin'))
		show_dialog.assert_called_once_with('plugin', refused)
		keep.assert_called_once_with(refused)

	def test_review_accepting_every_conflict_is_not_cancellation(self):
		conflicts = [_conflict()]
		with patch.object(
				plugin_binding_conflicts, 'find_conflicts', return_value=conflicts
		), patch.object(
				plugin_binding_conflicts,
				'show_plugin_binding_conflict_dialog', return_value=[]
		) as show_dialog, patch.object(
				plugin_binding_conflicts, 'keep_current'
		) as keep:
			self.assertTrue(plugin_binding_conflicts.review_plugin_bindings('/plugin'))
		show_dialog.assert_called_once_with('plugin', conflicts)
		keep.assert_called_once_with([])

	def assert_conflicts(self, expected, current, plugin):
		with _plugin({'keys': ['Space'], 'command': plugin}) as plugin_dir:
			with patch.object(
					plugin_binding_conflicts, 'load_json',
					return_value=([] if current is None else [
						{'keys': ['Space'], 'command': current}
					])
			), patch.object(
					plugin_binding_conflicts, 'load_user_bindings', return_value=[]
			):
				self.assertEqual(
					expected, plugin_binding_conflicts.find_conflicts(plugin_dir)
				)


def _plugin(bindings):
	class PluginDirectory:
		def __enter__(self):
			self.directory = TemporaryDirectory()
			_write_bindings(self.directory.name, 'Key Bindings.json', [bindings])
			return self.directory.name

		def __exit__(self, *args):
			self.directory.cleanup()
	return PluginDirectory()


def _write_bindings(directory, filename, contents):
	with open(os.path.join(directory, filename), 'w', encoding='utf-8') as file:
		json.dump(contents, file)


def _conflict():
	return plugin_binding_conflicts.BindingConflict(
		'Space', 'toggle_selection', 'plugin_action'
	)
