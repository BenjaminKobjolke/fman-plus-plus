import unittest
from unittest.mock import MagicMock, patch

from fman.impl import demo_environment


class DemoEnvironmentTest(unittest.TestCase):
	@patch.object(demo_environment, '_broadcast_environment_change')
	@patch.object(demo_environment, 'winreg')
	def test_set_demo_value_writes_user_string_and_broadcasts(
		self, winreg, broadcast,
	):
		key = MagicMock()
		winreg.HKEY_CURRENT_USER = object()
		winreg.KEY_SET_VALUE = 2
		winreg.REG_SZ = 1
		winreg.OpenKey.return_value.__enter__.return_value = key

		demo_environment.set_demo_environment_value(r'C:\first')

		winreg.OpenKey.assert_called_once_with(
			winreg.HKEY_CURRENT_USER, 'Environment', 0, winreg.KEY_SET_VALUE,
		)
		winreg.SetValueEx.assert_called_once_with(
			key, 'FMAN_REFRESH_TEST', 0, winreg.REG_SZ, r'C:\first',
		)
		broadcast.assert_called_once_with()


