import json
import os
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import MagicMock, patch

from fman.impl.app_error_report import AppErrorReporter
from fman.impl.ui_command_error_fixture import (
	CONFIG_NAME, FIXTURE_MARKER, SESSION_NAME, start_development_fixture,
)
from fman.impl.ui_error_report_server import UiErrorReportServer
from fman.impl.util.settings import Settings


def _resolved(temp):
	# The fman-ui driver writes resolved session paths (tools/fman_ui), which
	# fman compares exactly; macOS's temp folder is under the /var link.
	return Path(temp).resolve()


class UiCommandErrorFixtureTest(TestCase):
	def test_missing_marker_does_not_create_reporter_or_server(self):
		with patch.dict(os.environ, {}, clear=True):
			server_class = 'fman.impl.ui_command_error_fixture.UiErrorReportServer'
			with patch(server_class) as server:
				self.assertIsNone(start_development_fixture(
					'/tmp/profile', {}, '1.0', object()))
			server.assert_not_called()

	def test_marker_must_match_profile_and_valid_session_manifest(self):
		with tempfile.TemporaryDirectory() as temp:
			profile = _resolved(temp) / 'fman-ui' / 'session-1' / 'profile'
			profile.mkdir(parents=True)
			with patch.dict(os.environ, {
				FIXTURE_MARKER: str(profile), 'TEMP': str(profile.parents[2]),
			}, clear=True):
				with self.assertRaises((RuntimeError, ValueError)):
					start_development_fixture(str(profile), {}, '1.0', object())

	def test_configuration_must_match_profile_and_session_manifest(self):
		with tempfile.TemporaryDirectory() as temp:
			profile = _resolved(temp) / 'fman-ui' / 'session-1' / 'profile'
			local = profile / 'Local'
			local.mkdir(parents=True)
			(local / CONFIG_NAME).write_text(json.dumps({
				'session_id': 'other-session', 'profile': str(profile),
				'command': 'ui_command_error_fixture',
			}), encoding='utf-8')
			(profile.parent / SESSION_NAME).write_text(json.dumps({
				'session_id': 'session-1', 'command_error_fixture': {
					'session_id': 'session-1', 'profile': str(profile),
					'command': 'ui_command_error_fixture',
				},
			}), encoding='utf-8')
			with patch.dict(os.environ, {
				FIXTURE_MARKER: str(profile), 'TEMP': str(profile.parents[2]),
			}, clear=True):
				with self.assertRaises(RuntimeError):
					start_development_fixture(str(profile), {}, '1.0', object())

	def test_missing_or_malformed_configuration_is_rejected(self):
		with self._valid_fixture() as profile:
			config_path = profile / 'Local' / CONFIG_NAME
			config_path.unlink()
			with patch.dict(os.environ, {
				FIXTURE_MARKER: str(profile), 'TEMP': str(profile.parents[2]),
			}, clear=True):
				with self.assertRaisesRegex(RuntimeError, 'missing or malformed'):
					start_development_fixture(str(profile), {}, '1.0', object())
				config_path.write_text('{ malformed', encoding='utf-8')
				with self.assertRaisesRegex(RuntimeError, 'missing or malformed'):
					start_development_fixture(str(profile), {}, '1.0', object())

	def test_reporter_requires_automation_and_explicitly_disabled_settings(self):
		with self._valid_fixture() as profile:
			settings = {'scripting_api': {'enabled': True, 'automation': False},
				'error_reports': False, 'usage_metrics': False}
			with patch.dict(os.environ, {
				FIXTURE_MARKER: str(profile), 'TEMP': str(profile.parents[2]),
			}, clear=True):
				with self.assertRaises(RuntimeError):
					start_development_fixture(str(profile), settings, '1.0', object())
			for settings in (
				{'scripting_api': {'enabled': True, 'automation': True},
					'error_reports': True, 'usage_metrics': False},
				{'scripting_api': {'enabled': True, 'automation': True},
					'error_reports': False, 'usage_metrics': True},
			):
				with patch.dict(os.environ, {
					FIXTURE_MARKER: str(profile), 'TEMP': str(profile.parents[2]),
				}, clear=True):
					with self.assertRaises(RuntimeError):
						start_development_fixture(
							str(profile), settings, '1.0', object())

	def test_valid_fixture_gets_local_reporter_and_shutdown_ownership(self):
		with self._valid_fixture() as profile:
			server = _ServerFake()
			reporter = MagicMock(spec=AppErrorReporter)
			app = _AppFake()
			settings = Settings(str(profile / 'Local' / 'Settings.json'))
			settings['scripting_api'] = {'enabled': True, 'automation': True}
			settings['error_reports'] = False
			settings['usage_metrics'] = False
			with patch.dict(os.environ, {
				FIXTURE_MARKER: str(profile), 'TEMP': str(profile.parents[2]),
			}, clear=True), \
				patch('fman.impl.ui_command_error_fixture.UiErrorReportServer',
					MagicMock(spec=UiErrorReportServer, return_value=server)) \
					as server_factory, \
				patch('fman.impl.ui_command_error_fixture.AppErrorReporter',
					MagicMock(spec=AppErrorReporter, return_value=reporter)) \
					as reporter_factory:
				result = start_development_fixture(
					str(profile), settings, '1.0', app)
			server_factory.assert_called_once_with(profile, 'session-1')
			reporter_factory.assert_called_once_with(
				server.base_url, '1.0', settings)
			self.assertIs(reporter, result)
			app.aboutToQuit.callback()
			self.assertTrue(server.closed)

	def test_frozen_build_rejects_the_opt_in_fixture(self):
		with self._valid_fixture() as profile, \
			patch.dict(os.environ, {
				FIXTURE_MARKER: str(profile), 'TEMP': str(profile.parents[2]),
			}, clear=True), \
			patch('fman.impl.ui_command_error_fixture.is_frozen', return_value=True):
			with self.assertRaisesRegex(RuntimeError, 'development-only'):
				start_development_fixture(str(profile), {}, '1.0', object())

	def _valid_fixture(self):
		from contextlib import contextmanager

		@contextmanager
		def fixture():
			with tempfile.TemporaryDirectory() as temp:
				profile = _resolved(temp) / 'fman-ui' / 'session-1' / 'profile'
				local = profile / 'Local'
				local.mkdir(parents=True)
				fixture_data = {'session_id': 'session-1', 'profile': str(profile),
					'command': 'ui_command_error_fixture'}
				(local / CONFIG_NAME).write_text(
					json.dumps(fixture_data), encoding='utf-8')
				(profile.parent / SESSION_NAME).write_text(json.dumps({
					'session_id': 'session-1', 'command_error_fixture': fixture_data,
				}), encoding='utf-8')
				yield profile
		return fixture()


class _SignalFake:
	def connect(self, callback):
		self.callback = callback


class _AppFake:
	def __init__(self):
		self.aboutToQuit = _SignalFake()


class _ServerFake:
	base_url = 'http://127.0.0.1:49123'

	def __init__(self):
		self.closed = False

	def start(self):
		return self

	def close(self):
		self.closed = True
