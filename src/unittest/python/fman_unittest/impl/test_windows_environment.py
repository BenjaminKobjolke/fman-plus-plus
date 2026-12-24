import os
from unittest import TestCase
from unittest.mock import patch

from fman.impl import windows_environment


class ReadRegistryEnvironmentTest(TestCase):

	def test_merges_machine_and_user_values_and_expands_user_values(self):
		registry = _Registry({
			windows_environment._MACHINE_ENVIRONMENT_KEY: [
				('Path', r'C:\Windows', 1),
				('SystemRoot', r'C:\Windows', 1),
				('MachineOnly', 'machine', 1),
				('LiteralPercent', '%MachineOnly%', 1),
				('IgnoredNumber', 42, 4),
			],
			windows_environment._USER_ENVIRONMENT_KEY: [
				('PATH', r'%SystemRoot%\UserBin', 2),
				('UserOnly', r'%FMAN_PROCESS_VALUE%\user', 2),
			],
		})

		with patch.object(windows_environment, 'winreg', registry), \
				patch.dict(os.environ, {'FMAN_PROCESS_VALUE': 'process'}):
			values = windows_environment._read_registry_environment()

		self.assertEqual({
			'PATH': r'C:\Windows;C:\Windows\UserBin',
			'SystemRoot': r'C:\Windows',
			'MachineOnly': 'machine',
			'LiteralPercent': '%MachineOnly%',
			'UserOnly': r'process\user',
		}, values)

	def test_user_value_replaces_machine_value_except_for_path(self):
		registry = _Registry({
			windows_environment._MACHINE_ENVIRONMENT_KEY: [
				('Path', r'%SystemRoot%\system32;', 2),
				('SystemRoot', r'C:\Windows', 1),
				('TEMP', r'C:\Windows\TEMP', 1),
			],
			windows_environment._USER_ENVIRONMENT_KEY: [
				('Path', r'C:\UserBin', 1),
				('TEMP', r'C:\Users\me\Temp', 1),
			],
		})

		with patch.object(windows_environment, 'winreg', registry):
			values = windows_environment._read_registry_environment()

		self.assertEqual(r'C:\Windows\system32;C:\UserBin', values['Path'])
		self.assertEqual(r'C:\Users\me\Temp', values['TEMP'])

	def test_machine_user_name_is_not_taken_from_the_registry(self):
		registry = _Registry({
			windows_environment._MACHINE_ENVIRONMENT_KEY: [
				('USERNAME', 'SYSTEM', 1),
			],
			windows_environment._USER_ENVIRONMENT_KEY: [],
		})

		with patch.object(windows_environment, 'winreg', registry):
			values = windows_environment._read_registry_environment()

		self.assertNotIn('USERNAME', values)

	def test_refresh_removes_deleted_registry_names_but_preserves_process_values(self):
		with patch.dict(os.environ, {
			'FMAN_REGISTRY_OLD': 'old',
			'FMAN_PROCESS_ONLY': 'keep',
			'FMAN_REGISTRY_CHANGED': 'stale',
		}, clear=True), patch.object(
			windows_environment, '_registry_names', {
				'fman_registry_old', 'fman_registry_changed'
			}, create=True
		), patch.object(
			windows_environment, '_read_registry_environment',
			return_value={'FMAN_REGISTRY_CHANGED': 'fresh', 'FMAN_NEW': 'new'}
		):
			windows_environment.refresh_environment()
			self.assertEqual('fresh', os.environ['FMAN_REGISTRY_CHANGED'])
			self.assertEqual('new', os.environ['FMAN_NEW'])
			self.assertEqual('keep', os.environ['FMAN_PROCESS_ONLY'])
			self.assertNotIn('FMAN_REGISTRY_OLD', os.environ)

	def test_registry_name_reconciliation_is_case_insensitive(self):
		with patch.dict(os.environ, {'fman_registry_value': 'old'}, clear=True), \
				patch.object(
					windows_environment, '_registry_names', {'fman_registry_value'},
					create=True
				), patch.object(
					windows_environment, '_read_registry_environment',
					return_value={'Fman_Registry_Value': 'new'}
				):
			windows_environment.refresh_environment()
			self.assertEqual('new', os.environ['Fman_Registry_Value'])
			self.assertEqual(
				1, sum(name.casefold() == 'fman_registry_value' for name in os.environ)
			)

	def test_registry_read_error_leaves_process_environment_unchanged(self):
		with patch.dict(os.environ, {'FMAN_VALUE': 'before'}, clear=True), \
				patch.object(
					windows_environment, '_read_registry_environment',
					side_effect=OSError('registry unavailable')
				):
			self.assertFalse(windows_environment.refresh_environment())
			self.assertEqual({'FMAN_VALUE': 'before'}, dict(os.environ))


class _Registry:
	HKEY_LOCAL_MACHINE = 'machine-root'
	HKEY_CURRENT_USER = 'user-root'
	REG_SZ = 1
	REG_EXPAND_SZ = 2

	def __init__(self, values):
		self.values = values

	def OpenKey(self, root, path):
		return _RegistryKey(self.values[path])

	def QueryInfoKey(self, key):
		return 0, len(key.values), 0

	def EnumValue(self, key, index):
		return key.values[index]


class _RegistryKey:
	def __init__(self, values):
		self.values = values

	def __enter__(self):
		return self

	def __exit__(self, *exc):
		return False
