from core.known_folders import is_shell_name, known_folder_path, \
	resolve_shell_name
from fman import PLATFORM
from unittest import TestCase, skipUnless
from unittest.mock import patch

import os

class ResolveShellNameTest(TestCase):
	def test_joins_subpath_to_resolved_folder(self):
		with patch(
			'core.known_folders.known_folder_path', return_value='C:\\X'
		) as lookup:
			result = resolve_shell_name('shell:SendTo\\a\\b')
		lookup.assert_called_once_with('SendTo')
		self.assertEqual(os.path.join('C:\\X', 'a\\b'), result)
	def test_forward_slash_separates_subpath_too(self):
		with patch('core.known_folders.known_folder_path', return_value='C:\\X'):
			self.assertEqual(
				os.path.join('C:\\X', 'a'), resolve_shell_name('shell:sendto/a')
			)
	def test_bare_name_is_the_folder_itself(self):
		with patch('core.known_folders.known_folder_path', return_value='C:\\X'):
			self.assertEqual('C:\\X', resolve_shell_name('shell:startup'))
	def test_unknown_name_is_none(self):
		with patch('core.known_folders.known_folder_path', return_value=None):
			self.assertIsNone(resolve_shell_name('shell:nope'))

class IsShellNameTest(TestCase):
	def test_prefix_is_case_insensitive(self):
		self.assertTrue(is_shell_name('SHELL:startup'))
	def test_prefix_must_start_the_query(self):
		self.assertFalse(is_shell_name('C:\\shell:x'))
		self.assertFalse(is_shell_name('shells'))

@skipUnless(PLATFORM == 'Windows', 'Known folders only exist on Windows.')
class KnownFolderPathTest(TestCase):
	def test_startup_is_an_existing_directory(self):
		self.assertTrue(os.path.isdir(known_folder_path('startup')))
	def test_virtual_folder_is_none(self):
		self.assertIsNone(known_folder_path('RecycleBinFolder'))
	def test_unknown_name_is_none(self):
		self.assertIsNone(known_folder_path('fman-no-such-folder'))
