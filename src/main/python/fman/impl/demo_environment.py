"""Manage the temporary environment value used by the visual demo."""

try:
	import winreg
except ImportError:
	winreg = None

from fman.impl.command_path import _broadcast_environment_change


_ENVIRONMENT_KEY = 'Environment'
_VARIABLE_NAME = 'FMAN_REFRESH_TEST'


def set_demo_environment_value(value):
	"""Set the demo's user value and notify running Windows applications."""
	if winreg is None:
		raise OSError('The Windows registry is unavailable')
	with winreg.OpenKey(
		winreg.HKEY_CURRENT_USER, _ENVIRONMENT_KEY, 0, winreg.KEY_SET_VALUE
	) as key:
		winreg.SetValueEx(key, _VARIABLE_NAME, 0, winreg.REG_SZ, value)
	_broadcast_environment_change()
