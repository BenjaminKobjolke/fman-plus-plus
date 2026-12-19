import os
from unittest import TestCase
from unittest.mock import patch

from fman.impl.util.frozen_environment import prepare_frozen_environment


class PrepareFrozenEnvironmentTest(TestCase):
	@patch('fman.impl.util.frozen_environment.ctypes.windll.kernel32.SetDllDirectoryW')
	@patch.dict('os.environ', {
		'PATH': r'C:\bundle;C:\bundle\_internal;C:\Windows;C:\bundle2',
		'QT_PLUGIN_PATH': r'C:\bundle\plugins',
		'KEEP_SETTING': 'value',
	}, clear=True)
	def test_removes_bundle_state_and_resets_dll_directory(self, set_dll_directory):
		prepare_frozen_environment(r'C:\bundle')

		self.assertEqual(r'C:\Windows;C:\bundle2', os.environ['PATH'])
		self.assertNotIn('QT_PLUGIN_PATH', os.environ)
		self.assertEqual('value', os.environ['KEEP_SETTING'])
		set_dll_directory.assert_called_once_with(None)

	@patch('fman.impl.util.frozen_environment.ctypes.windll.kernel32.SetDllDirectoryW')
	@patch.dict('os.environ', {'QT_QPA_PLATFORM_PLUGIN_PATH': 'x'}, clear=True)
	def test_missing_path_and_repeated_cleanup(self, set_dll_directory):
		prepare_frozen_environment(r'C:\bundle')
		prepare_frozen_environment(r'C:\bundle')

		self.assertEqual('', os.environ['PATH'])
		self.assertNotIn('QT_QPA_PLATFORM_PLUGIN_PATH', os.environ)
		self.assertEqual(2, set_dll_directory.call_count)
