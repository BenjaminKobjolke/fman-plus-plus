import os
from pathlib import Path
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fman.impl.app_error_report import AppErrorReporter
from fman.impl.ui_error_report_server import (
	UiErrorReportServer, _atomic_json, _read_json,
)


class UiErrorReportServerIntegrationTest(TestCase):
	"""The single loopback integration test for the local reporting fixture."""

	def test_real_reporter_delivers_manual_redacted_payload_and_receiver_stops(self):
		with tempfile.TemporaryDirectory() as temp:
			server = UiErrorReportServer(Path(temp), 'session-1').start()
			try:
				import requests
				real_post = requests.post
				attempted_destinations = []

				def guarded_post(url, *args, **kwargs):
					attempted_destinations.append(url)
					if not url.startswith(server.base_url + '/'):
						raise AssertionError(
							'Report transport tried a non-local destination.')
					return real_post(url, *args, **kwargs)

				with patch.dict(os.environ, {
					'NO_PROXY': '127.0.0.1,localhost',
					'no_proxy': '127.0.0.1,localhost',
				}), patch('fman.impl.app_error_report.requests.post',
					side_effect=guarded_post):
					reporter = AppErrorReporter(
						server.base_url, '1.0', {'error_reports': False})
					report = reporter.create_report(RuntimeError(
						'fixture token=fake_fixture_token_20503 '
						'email=fixture-report@example.invalid'), kind='plugin')
					report['kind'] = 'manual'
					self.assertTrue(reporter.send(report))
					deadline = time.monotonic() + 5
					while time.monotonic() < deadline:
						snapshot = server.read_receipts()
						if snapshot.receipts:
							break
						time.sleep(.02)
					self.assertEqual(1, len(snapshot.receipts))
					captured = snapshot.receipts[0].report
					self.assertEqual('manual', captured['kind'])
					self.assertNotIn('fake_fixture_token_20503', captured['message'])
					self.assertNotIn(
						'fixture-report@example.invalid', captured['message'])
					self.assertEqual([server.base_url + '/api/v1/app-errors'],
						attempted_destinations)

				with patch.dict(os.environ, {
					'NO_PROXY': '127.0.0.1,localhost',
					'no_proxy': '127.0.0.1,localhost',
				}):
					wrong_path = Request(
						server.base_url + '/wrong', data=b'{}',
						headers={'Content-Type': 'application/json'})
					with self.assertRaises(HTTPError):
						urlopen(wrong_path, timeout=2)
					wrong_type = Request(
						server.base_url + '/api/v1/app-errors', data=b'{}',
						headers={'Content-Type': 'text/plain'})
					with self.assertRaises(HTTPError):
						urlopen(wrong_type, timeout=2)
					bad_request = Request(
						server.base_url + '/api/v1/app-errors', data=b'[]',
						headers={'Content-Type': 'application/json'})
					with self.assertRaises(HTTPError):
						urlopen(bad_request, timeout=2)
					large_request = Request(
						server.base_url + '/api/v1/app-errors',
						data=b' ' * (128 * 1024 + 1),
						headers={'Content-Type': 'application/json'})
					with self.assertRaises(HTTPError):
						urlopen(large_request, timeout=2)
					self.assertEqual(1, len(server.read_receipts().receipts))
			finally:
				thread = server._thread
				server.close()
				self.assertFalse(thread.is_alive())


class AtomicJsonTest(TestCase):
	def test_read_json_retries_when_windows_denies_the_open(self):
		original = Path.read_text
		with tempfile.TemporaryDirectory() as temp:
			path = Path(temp) / 'snapshot.json'
			path.write_text('{"ready": true}', encoding='utf-8')
			with patch.object(Path, 'read_text',
					side_effect=[PermissionError(), original(path, encoding='utf-8')]):
				self.assertEqual({'ready': True}, _read_json(path))

	def test_retries_when_windows_denies_the_replace(self):
		with tempfile.TemporaryDirectory() as temp:
			with patch.object(Path, 'replace',
					side_effect=[PermissionError(), None]) as replace:
				_atomic_json(Path(temp) / 'snapshot.json', {})
			self.assertEqual(2, replace.call_count)
