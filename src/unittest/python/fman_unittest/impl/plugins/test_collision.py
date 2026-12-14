"""Tests for choosing which of two clashing plugin copies to offer removing."""
from fman.impl.plugins import PluginSupport
from fman.impl.plugins.collision import collision_message, installed_ref, \
	remove_plugin_copy, removable_plugin_dir, short_label, suggest_removal
from os.path import join
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import json
import os


def make_plugin(parent, name, metadata=None):
	plugin_dir = join(parent, name)
	os.makedirs(plugin_dir)
	if metadata is not None:
		with open(join(plugin_dir, 'Plugin.json'), 'w', encoding='utf-8') as f:
			json.dump(metadata, f)
	return plugin_dir


class InstalledRefTest(TestCase):
	def test_reads_ref(self):
		self.assertEqual('v1.2', installed_ref(self._plugin({'ref': 'v1.2'})))
	def test_falls_back_to_legacy_version(self):
		self.assertEqual('0.3', installed_ref(self._plugin({'version': '0.3'})))
	def test_without_metadata_is_empty(self):
		self.assertEqual('', installed_ref(self._plugin(None)))
	def test_non_dict_metadata_is_empty(self):
		self.assertEqual('', installed_ref(self._plugin(['v1'])))
	def _plugin(self, metadata):
		return make_plugin(self._tmp.name, 'Plugin', metadata)
	def setUp(self):
		self._tmp = TemporaryDirectory()
		self.addCleanup(self._tmp.cleanup)


class SuggestRemovalTest(TestCase):
	def test_suggests_the_copy_that_is_not_a_release(self):
		release = make_plugin(self._tmp.name, 'Release', {'ref': 'v1'})
		local = make_plugin(self._tmp.name, 'Local')
		self.assertEqual(local, suggest_removal([local, release]))
		self.assertEqual(local, suggest_removal([release, local]))
	def test_no_suggestion_when_both_are_releases(self):
		first = make_plugin(self._tmp.name, 'A', {'ref': 'v1'})
		second = make_plugin(self._tmp.name, 'B', {'ref': 'v2'})
		self.assertIsNone(suggest_removal([first, second]))
	def test_no_suggestion_when_neither_is_a_release(self):
		first = make_plugin(self._tmp.name, 'A')
		second = make_plugin(self._tmp.name, 'B')
		self.assertIsNone(suggest_removal([first, second]))
	def setUp(self):
		self._tmp = TemporaryDirectory()
		self.addCleanup(self._tmp.cleanup)


class RemovablePluginDirTest(TestCase):
	def test_package_of_installed_plugin(self):
		init = join(self._data, 'Plugins', 'User', 'Fav', 'fav', '__init__.py')
		self.assertEqual(
			join(self._data, 'Plugins', 'User', 'Fav'), self._removable(init)
		)
	def test_package_outside_plugins_folder_is_not_removable(self):
		init = join(self._data, 'Python', 'Lib', 'json', '__init__.py')
		self.assertIsNone(self._removable(init))
	def test_module_that_is_not_a_package_is_not_removable(self):
		module = join(self._data, 'Plugins', 'User', 'Fav', 'fav.py')
		self.assertIsNone(self._removable(module))
	def test_module_without_file_is_not_removable(self):
		self.assertIsNone(self._removable(None))
	def _removable(self, init_file):
		with patch('fman.impl.plugins.collision.DATA_DIRECTORY', self._data):
			return removable_plugin_dir(init_file)
	def setUp(self):
		self._data = r'C:\fman-data'


class CollisionMessageTest(TestCase):
	def test_names_package_both_copies_and_their_origin(self):
		with TemporaryDirectory() as tmp:
			release = make_plugin(join(tmp, 'Third-party'), 'Fav', {'ref': 'v1'})
			local = make_plugin(join(tmp, 'User'), 'Fav')
			message = collision_message('fav', [release, local], local)
		self.assertIn("'fav'", message)
		self.assertIn(release + ' (installed release v1)', message)
		self.assertIn(local + ' (local copy)', message)
		self.assertIn(short_label(local), message)
	def test_short_label_keeps_parent_folder(self):
		self.assertEqual(
			join('User', 'Fav'), short_label(join('C:\\', 'Plugins', 'User', 'Fav'))
		)


class RemovePluginCopyTest(TestCase):
	def test_unloads_trashes_and_reloads(self):
		with patch('fman.impl.plugins.collision.move_to_trash') as trash:
			remove_plugin_copy(self._support, r'C:\Plugins\User\Fav')
		self._support.unload_plugin.assert_called_once_with(r'C:\Plugins\User\Fav')
		trash.assert_called_once()
		self._support.run_application_command.assert_called_once_with(
			'reload_plugins'
		)
	def test_plugin_that_is_not_loaded_is_still_trashed(self):
		self._support.unload_plugin.side_effect = ValueError('not loaded')
		with patch('fman.impl.plugins.collision.move_to_trash') as trash:
			remove_plugin_copy(self._support, r'C:\Plugins\User\Fav')
		trash.assert_called_once()
	def test_failed_trash_still_reloads_and_raises(self):
		with patch(
			'fman.impl.plugins.collision.move_to_trash',
			side_effect=OSError('locked')
		):
			with self.assertRaises(OSError):
				remove_plugin_copy(self._support, r'C:\Plugins\User\Fav')
		self._support.run_application_command.assert_called_once_with(
			'reload_plugins'
		)
	def setUp(self):
		self._support = MagicMock(spec=PluginSupport)
