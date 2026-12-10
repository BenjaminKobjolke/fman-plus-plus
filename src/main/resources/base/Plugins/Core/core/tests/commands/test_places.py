from core.commands.places import _env_dir
from core.commands.util import shell_folder
from os.path import expanduser
from unittest import TestCase, skipUnless
from unittest.mock import patch

import os

from fman import DATA_DIRECTORY, PLATFORM

class GoToPluginsDirectoryTest(TestCase):
	def test_is_plugins_folder_in_data_directory(self):
		from core.commands.places import GoToPluginsDirectory

		self.assertEqual(
			os.path.join(DATA_DIRECTORY, 'Plugins'),
			GoToPluginsDirectory(None).get_directory()
		)

class OpenSettingsTest(TestCase):
	def test_is_settings_folder_in_data_directory(self):
		from core.commands.places import OpenSettings

		self.assertEqual(
			os.path.join(DATA_DIRECTORY, 'Plugins', 'User', 'Settings'),
			OpenSettings(None).get_directory()
		)

	def test_aliases(self):
		from core.commands.places import OpenSettings

		self.assertEqual(('Open Settings', 'Open Preferences'), OpenSettings.aliases)

@skipUnless(PLATFORM == 'Windows', 'The network location only exists on Windows.')
class GoToNetworkTest(TestCase):
	def test_aliases(self):
		from core.commands.places import GoToNetwork

		self.assertEqual(('Go to network',), GoToNetwork.aliases)

	def test_opens_network_root(self):
		from core.commands.places import GoToNetwork
		from fman import DirectoryPane
		from unittest.mock import MagicMock

		pane = MagicMock(spec=DirectoryPane)
		GoToNetwork(pane)()

		pane.run_command.assert_called_once_with(
			'open_directory', {'url': 'network://'}
		)

class EnvDirTest(TestCase):
	def test_unset_variable_is_none(self):
		# None means "no such place on this machine", which is what makes the
		# command hide itself instead of offering a dead row.
		with patch.dict(os.environ, {}, clear=True):
			self.assertIsNone(_env_dir('FMAN_TEST_NOT_SET'))
	def test_empty_variable_is_none(self):
		with patch.dict(os.environ, {'FMAN_TEST_EMPTY': ''}):
			self.assertIsNone(_env_dir('FMAN_TEST_EMPTY'))
	def test_set_variable(self):
		with patch.dict(os.environ, {'FMAN_TEST_DIR': r'C:\Some\Dir'}):
			self.assertEqual(r'C:\Some\Dir', _env_dir('FMAN_TEST_DIR'))

class ShellFolderTest(TestCase):
	@skipUnless(PLATFORM == 'Windows', 'The registry only exists on Windows.')
	def test_falls_back_when_registry_read_fails(self):
		import winreg
		with patch.object(winreg, 'OpenKey', side_effect=OSError):
			self.assertEqual(
				expanduser('~/Desktop'), shell_folder('Desktop', '~/Desktop')
			)
	@skipUnless(PLATFORM == 'Windows', 'The registry only exists on Windows.')
	def test_registry_value_wins(self):
		# The whole point of the registry lookup: OneDrive moves Desktop away
		# from ~/Desktop, and only the registry knows where to.
		with patch(
			'core.commands.util._query_shell_folder',
			return_value=r'C:\Users\me\OneDrive\Desktop'
		):
			self.assertEqual(
				r'C:\Users\me\OneDrive\Desktop',
				shell_folder('Desktop', '~/Desktop')
			)
	@skipUnless(PLATFORM != 'Windows', 'Tests the non-Windows code path.')
	def test_fallback_on_other_platforms(self):
		self.assertEqual(
			expanduser('~/Desktop'), shell_folder('Desktop', '~/Desktop')
		)

@skipUnless(PLATFORM == 'Windows', 'Shell folders only exist on Windows.')
class ShellFolderCommandsTest(TestCase):
	def test_aliases(self):
		from core.commands.places import GoToRecent, GoToSendTo, GoToStartup

		self.assertEqual(('Go to Startup folder',), GoToStartup.aliases)
		self.assertEqual(('Go to SendTo folder',), GoToSendTo.aliases)
		self.assertEqual(('Go to Recent folder',), GoToRecent.aliases)

	def test_startup_asks_windows_for_the_folder(self):
		from core.commands.places import GoToStartup

		with patch(
			'core.commands.places.known_folder_path', return_value=r'C:\S'
		) as lookup:
			self.assertEqual(r'C:\S', GoToStartup(None).get_directory())
		lookup.assert_called_once_with('Startup')
