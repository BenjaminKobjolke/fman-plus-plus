"""Compare the values fman shares with fman-api to the contract submodule."""

from core.described_changes import ChangeOperationType
from core.fman_api_models import SyncedSettingsDocument
from core.plugin_list import PluginOs, PluginSource
from core.settings_sync import SyncedSettingsKind
from fman.impl.app_error_report import AppErrorKind, AppErrorReporter
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

import json


_CONTRACT_FILE = Path(__file__).resolve().parents[5] / 'contract' / 'enums.json'

_APP_ENUMS = {
	'AppErrorKind': AppErrorKind,
	'ChangeOperationType': ChangeOperationType,
	'PluginOs': PluginOs,
	'PluginSource': PluginSource,
	'SyncedSettingsKind': SyncedSettingsKind,
	'SyncedSettingsOs': PluginOs,
}


@skipUnless(
	_CONTRACT_FILE.is_file(), 'the contract submodule is not checked out')
class ApiContractTest(TestCase):
	def setUp(self):
		self.contract = json.loads(_CONTRACT_FILE.read_text(encoding='utf-8'))

	def test_every_contract_enum_is_mapped(self):
		self.assertEqual(set(self.contract), set(_APP_ENUMS))

	def test_app_values_match_the_contract(self):
		for name, app_enum in _APP_ENUMS.items():
			with self.subTest(name):
				app_values = {item.value for item in app_enum}
				contract_values = set(self.contract[name]['values'])
				direction = self.contract[name]['direction']
				if direction == 'api_to_client':
					self.assertEqual(contract_values, app_values)
				elif direction == 'client_to_api':
					self.assertLessEqual(app_values, contract_values)
				else:
					self.fail('Unknown direction %r' % direction)

	def test_error_reports_send_a_contract_platform(self):
		contract_values = self.contract['SyncedSettingsOs']['values']
		self.assertIn(self._get_reported_platform(), contract_values)
		for platform in PluginOs:
			with self.subTest(platform.value), patch(
				'fman.impl.app_error_report.PLATFORM', platform.value
			):
				reported = self._get_reported_platform()
				self.assertEqual(platform.value, reported)
				self.assertIn(reported, contract_values)

	def test_synced_settings_accept_every_contract_value(self):
		for os_name in self.contract['SyncedSettingsOs']['values']:
			for kind in self.contract['SyncedSettingsKind']['values']:
				with self.subTest(os=os_name, kind=kind):
					is_list = kind in ('key_bindings', 'viewer_key_bindings')
					document = SyncedSettingsDocument.from_json({
						'os': os_name, 'kind': kind, 'revision': 1,
						'content': [] if is_list else {},
						'updated_at': '2026-12-25T00:00:00Z',
					})
					self.assertEqual((os_name, kind), (document.os, document.kind))

	def _get_reported_platform(self):
		reporter = AppErrorReporter('https://example.invalid', '1.2.3', {})
		return reporter.create_report(RuntimeError('broken'))['platform']
