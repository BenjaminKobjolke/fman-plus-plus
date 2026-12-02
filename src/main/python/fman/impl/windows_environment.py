"""Read and reconcile the Windows environment stored in the registry."""

import os
import re

try:
	import winreg
except ImportError:
	winreg = None


_MACHINE_ENVIRONMENT_KEY = (
	r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
)
_USER_ENVIRONMENT_KEY = r'Environment'
_registry_names = set()
_VARIABLE = re.compile(r'%([^%]+)%')


def _read_registry_environment():
	"""Read machine and user environment values, with user values taking precedence."""
	if winreg is None:
		raise OSError('Windows registry is unavailable')

	values = {}
	for root, path in (
		(winreg.HKEY_LOCAL_MACHINE, _MACHINE_ENVIRONMENT_KEY),
		(winreg.HKEY_CURRENT_USER, _USER_ENVIRONMENT_KEY),
	):
		try:
			with winreg.OpenKey(root, path) as key:
				count = winreg.QueryInfoKey(key)[1]
				for index in range(count):
					name, value, value_type = winreg.EnumValue(key, index)
					if value_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
						continue
					values[name.casefold()] = (name, value, value_type)
		except FileNotFoundError:
			continue

	merged_values = {key: value for key, (_, value, _) in values.items()}
	for name, value in os.environ.items():
		merged_values.setdefault(name.casefold(), value)
	return {
		name: _expand_value(value, merged_values)
		if value_type == winreg.REG_EXPAND_SZ else value
		for name, value, value_type in values.values()
	}


def _expand_value(value, values, resolving=None):
	"""Expand registry references against merged registry values, case-insensitively."""
	resolving = set() if resolving is None else resolving

	def replace(match):
		key = match.group(1).casefold()
		if key not in values or key in resolving:
			return match.group(0)
		resolving.add(key)
		try:
			return _VARIABLE.sub(replace, values[key])
		finally:
			resolving.remove(key)

	return _VARIABLE.sub(replace, value)


def refresh_environment():
	"""Atomically update registry-owned process variables and retain
	process-only ones."""
	global _registry_names
	try:
		values = _read_registry_environment()
	except OSError:
		return False
	new_names = {name.casefold() for name in values}

	current_names = {name.casefold(): name for name in os.environ}
	for name in _registry_names - new_names:
		current = current_names.get(name)
		if current is not None:
			del os.environ[current]

	for name, value in values.items():
		current = current_names.get(name.casefold())
		if current is not None and current != name:
			del os.environ[current]
		os.environ[name] = value

	_registry_names = new_names
	return True
