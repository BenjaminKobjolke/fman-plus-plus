"""Tests for the owned command-error demo recording launch."""

import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'main' / 'python'))
if 'fman' in sys.modules and not hasattr(sys.modules['fman'], '__path__'):
	del sys.modules['fman']
from command_error_recording import (
	RecordingOptions, record_command_error_demo, run_owned_recording,
)
from command_error_fixture import prepare_fixture, read_startup_metadata
from fman.impl.app_error_report import AppErrorReporter
from fman.impl.ui_error_report_server import UiErrorReportServer

ROOT = Path(__file__).resolve().parent.parent


class CommandErrorRecordingTest(TestCase):
	def _recording_fixture(self, temp):
		profile = Path(temp) / 'fman-ui' / 'owned-session' / 'profile'
		local = profile / 'Local'
		local.mkdir(parents=True)
		(local / 'Settings.json').write_text(json.dumps({
			'error_reports': False, 'usage_metrics': False,
		}), encoding='utf-8')
		session = {
			'session_id': 'owned-session', 'profile': str(profile),
			'command_error_fixture': {
				'session_id': 'owned-session', 'start_id': 'start-1',
				'endpoint': 'http://127.0.0.1:12345',
			},
		}
		options = RecordingOptions(34567, 1920, 1080,
			Path(temp) / 'evidence.json')
		return session, options

	def test_recording_collects_zero_zero_one_and_saves_redacted_receipt(self):
		with TemporaryDirectory() as temp:
			session, options = self._recording_fixture(temp)
			fixture_dialog = {'type': 'QMessageBox', 'text':
				'UI_COMMAND_ERROR_FIXTURE synthetic failure'}
			dialogs = iter((fixture_dialog, None, fixture_dialog, None))
			reports = iter((0, 0, 0, 1))
			dialog_count = 0
			def api(_session, method, path):
				nonlocal dialog_count
				self.assertEqual('GET', method)
				if path == '/v1/dialog':
					dialog_count += 1
					return {'dialog': next(dialogs)}
				return {
					'message_id': 4 if dialog_count >= 4 else 3,
					'message_text': 'Error report sent.' if dialog_count >= 4
						else 'Theme changed',
					'current_text': 'Error report sent.' if dialog_count >= 4
						else 'Theme changed',
					'active': True, 'visible': True,
				}
			def readout(_session):
				count = next(reports)
				return {
					'session_id': 'owned-session', 'start_id': 'start-1',
					'endpoint': 'http://127.0.0.1:12345',
					'receipt_count': count,
					'reports': [] if count == 0 else [{
						'kind': 'manual', 'message':
							'UI_COMMAND_ERROR_FIXTURE synthetic; token=<redacted>; '
							'email=<redacted>',
						'stack': 'UI_COMMAND_ERROR_FIXTURE token=<redacted> '
							'email=<redacted>',
					}],
				}
			with patch('command_error_recording.command_error_reports', readout):
				result = record_command_error_demo(
					session, options, api, timeout_s=2, poll_interval_s=0)
			self.assertEqual([0, 0, 0, 1], [
				item['receipt_count'] for item in result['observations']])
			self.assertEqual(['dialog', 'dismissed', 'send_dialog', 'sent'], [
				item['state'] for item in result['observations']])
			self.assertTrue(options.evidence.is_file())
			saved = json.loads(options.evidence.read_text(encoding='utf-8'))
			self.assertEqual('owned-session', saved['session_id'])
			self.assertEqual(1, saved['readout']['receipt_count'])
			self.assertNotIn('fake_fixture_token_20503', json.dumps(saved))
			self.assertNotIn('fixture-report@example.invalid', json.dumps(saved))

	def test_recording_rejects_bad_receipts_settings_and_early_app_exit(self):
		with TemporaryDirectory() as temp:
			session, options = self._recording_fixture(temp)
			with patch('command_error_recording.command_error_reports',
					return_value={
						'session_id': 'owned-session', 'start_id': 'start-1',
						'receipt_count': 1, 'reports': [],
					}), \
				self.assertRaisesRegex(RuntimeError, 'before the dialog'):
				record_command_error_demo(
					session, options, lambda *_: {'dialog': None},
					timeout_s=1, poll_interval_s=0)
			self.assertFalse(options.evidence.exists())
			local_settings = Path(session['profile']) / 'Local' / 'Settings.json'
			local_settings.write_text(
				json.dumps({'error_reports': True, 'usage_metrics': False}),
				encoding='utf-8')
			with self.assertRaisesRegex(RuntimeError, 'must stay disabled'):
				record_command_error_demo(session, options, lambda *_: {})
			local_settings.write_text(json.dumps({
				'error_reports': False, 'usage_metrics': False,
			}), encoding='utf-8')
			inside_session = RecordingOptions(
				34567, 1920, 1080,
				Path(session['profile']).parent / 'evidence.json')
			with self.assertRaisesRegex(RuntimeError, 'outside the temporary session'):
				record_command_error_demo(session, inside_session, lambda *_: {})
			with self.assertRaisesRegex(RuntimeError, 'app stopped'):
				record_command_error_demo(
					session, options,
					lambda *_: (_ for _ in ()).throw(RuntimeError('app stopped')))
			with patch('command_error_recording.command_error_reports',
					return_value={
						'session_id': 'owned-session', 'start_id': 'start-1',
						'receipt_count': 0, 'reports': [],
					}), self.assertRaisesRegex(
					RuntimeError, 'app disconnected while waiting for dialog'):
				record_command_error_demo(
					session, options, self._disconnected_dialog_api,
					timeout_s=1, poll_interval_s=0)

	def _disconnected_dialog_api(self, _session, _method, path):
		if path == '/v1/status':
			return {'message_id': 0}
		raise ConnectionResetError()

	def test_recording_rejects_malformed_final_receipt_without_saving_evidence(self):
		with TemporaryDirectory() as temp:
			session, options = self._recording_fixture(temp)
			dialogs = iter((
				{'text': 'UI_COMMAND_ERROR_FIXTURE'}, None,
				{'text': 'UI_COMMAND_ERROR_FIXTURE'}, None,
			))
			readouts = iter((0, 0, 0, 1))
			status_calls = 0
			def api(_session, _method, path):
				nonlocal status_calls
				if path == '/v1/dialog':
					return {'dialog': next(dialogs)}
				status_calls += 1
				message_id = 1 if status_calls == 1 else 2
				return {
					'message_id': message_id,
					'message_text': 'Error report sent.',
					'current_text': 'Error report sent.',
					'active': True, 'visible': True,
				}
			def readout(_session):
				count = next(readouts)
				return {
					'session_id': 'owned-session', 'start_id': 'start-1',
					'receipt_count': count,
					'reports': [] if count == 0 else [{
						'kind': 'manual', 'message':
							'UI_COMMAND_ERROR_FIXTURE token=fake_fixture_token_20503',
						'stack': 'missing redaction evidence',
					}],
				}
			with patch('command_error_recording.command_error_reports', readout):
				with self.assertRaisesRegex(RuntimeError, 'unredacted|redaction'):
					record_command_error_demo(
						session, options, api, timeout_s=2, poll_interval_s=0)
			self.assertFalse(options.evidence.exists())

	def test_recording_timeout_is_nonzero_and_owned_cleanup_still_runs(self):
		with TemporaryDirectory() as temp:
			session, options = self._recording_fixture(temp)
			closed = []
			with patch('command_error_recording.command_error_reports',
					return_value={'receipt_count': 0, 'reports': []}):
				with self.assertRaisesRegex(TimeoutError, 'timed out'):
					run_owned_recording(
						options, lambda _: session,
						lambda owned, configured: record_command_error_demo(
							owned, configured,
							lambda *_: {'dialog': None}, timeout_s=0,
							poll_interval_s=0), closed.append)
			self.assertEqual([session], closed)

	def test_loopback_manual_delivery_is_saved_before_owned_cleanup(self):
		with TemporaryDirectory() as temp, \
				patch.dict(os.environ, {'TEMP': temp}):
			root = Path(temp) / 'fman-ui'
			session_root = root / 'owned-session'
			profile = session_root / 'profile'
			options = RecordingOptions(34567, 1920, 1080,
				Path(temp) / 'command-error-evidence.json')
			server_holder = []
			def start_session(_options):
				profile.mkdir(parents=True)
				(profile / 'Local').mkdir()
				(profile / 'Local' / 'Settings.json').write_text(json.dumps({
					'error_reports': False, 'usage_metrics': False,
				}), encoding='utf-8')
				prepare_fixture(profile, ROOT, 'owned-session')
				server = UiErrorReportServer(profile, 'owned-session').start()
				server_holder.append(server)
				metadata = read_startup_metadata(profile, 'owned-session')
				return {
					'session_id': 'owned-session', 'profile': str(profile),
					'command_error_fixture': metadata.to_dict(),
				}
			reporter = []
			dialog_count = 0
			def api(session, method, path):
				nonlocal dialog_count
				if method != 'GET':
					raise AssertionError(
						'Recording should only use read-only API calls.')
				if path == '/v1/status':
					changed = dialog_count >= 4
					return {
						'message_id': 2 if changed else 1,
						'message_text': 'Error report sent.' if changed else 'Ready',
						'current_text': 'Error report sent.' if changed else 'Ready',
						'active': True, 'visible': True,
					}
				dialog_count += 1
				if dialog_count == 4:
					reporter[0].send(reporter[0].create_report(
						RuntimeError(
							'UI_COMMAND_ERROR_FIXTURE token=fake_fixture_token_20503 '
							'email=fixture-report@example.invalid'),
						kind='manual', stack=(
							'UI_COMMAND_ERROR_FIXTURE token=fake_fixture_token_20503 '
							'email=fixture-report@example.invalid')))
				return {'dialog': ({'type': 'QMessageBox', 'text':
					'UI_COMMAND_ERROR_FIXTURE'} if dialog_count in (1, 3) else None)}
			def record(session, configured):
				fixture = session['command_error_fixture']
				reporter.append(AppErrorReporter(
					fixture['endpoint'], 'test', {'error_reports': False}))
				return record_command_error_demo(
					session, configured, api, timeout_s=5,
					poll_interval_s=.01)
			def close_owned(session):
				self.assertTrue(options.evidence.is_file())
				server_holder[0].close()
				shutil.rmtree(Path(session['profile']).parent)
			result = run_owned_recording(
				options, start_session, record, close_owned)
			self.assertEqual([0, 0, 0, 1], [
				item['receipt_count'] for item in result['observations']])
			self.assertFalse(session_root.exists())
			saved = json.loads(options.evidence.read_text(encoding='utf-8'))
			self.assertEqual(1, saved['readout']['receipt_count'])
			self.assertEqual('manual', saved['readout']['reports'][0]['kind'])
			self.assertNotIn('fake_fixture_token_20503', json.dumps(saved))
			self.assertNotIn('fixture-report@example.invalid', json.dumps(saved))
