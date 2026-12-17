"""Focused transport and listing-check dispatch integration coverage."""

from email.message import Message
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import dispatch
import listing_check
import session_api
from parser import parser


class SessionApiTest(unittest.TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.addCleanup(self.temp.cleanup)
		self.token_path = Path(self.temp.name) / 'token'
		self.token_path.write_text('fixture-token', encoding='utf-8')
		self.session = {'port': 12345, 'token_path': str(self.token_path)}

	@staticmethod
	def _response(payload):
		response = Mock()
		response.__enter__ = Mock(return_value=response)
		response.__exit__ = Mock(return_value=False)
		response.headers = Message()
		response.headers['Content-Type'] = 'application/json'
		response.read.return_value = json.dumps(payload).encode('utf-8')
		return response

	def test_default_and_override_request_timeout(self):
		with patch.object(session_api, 'urlopen',
			side_effect=[self._response({'ok': True}),
				self._response({'ok': True})]) as urlopen:
			self.assertEqual({'ok': True}, session_api.api(
				self.session, 'GET', '/v1/state'))
			self.assertEqual({'ok': True}, session_api.api(
				self.session, 'GET', '/v1/listing', timeout=0.25))
		self.assertEqual(3, urlopen.call_args_list[0].kwargs['timeout'])
		self.assertEqual(0.25, urlopen.call_args_list[1].kwargs['timeout'])
		self.assertEqual('Bearer fixture-token',
			urlopen.call_args_list[1].args[0].get_header('Authorization'))

	def test_invalid_timeout_is_rejected_before_transport(self):
		with patch.object(session_api, 'urlopen') as urlopen:
			for timeout in (0, -1, float('inf'), float('nan'), True, '3'):
				with self.subTest(timeout=timeout), self.assertRaises(ValueError):
					session_api.api(
						self.session, 'GET', '/v1/state', timeout=timeout)
			urlopen.assert_not_called()


class ListingCheckDispatchIntegrationTest(unittest.TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.addCleanup(self.temp.cleanup)
		self.token_path = Path(self.temp.name) / 'token'
		self.token_path.write_text('fixture-token', encoding='utf-8')
		self.session = {
			'port': 12345, 'token_path': str(self.token_path),
			'session_id': 'integration-session',
		}
		self.now = [0.0]

	@staticmethod
	def _response(payload):
		response = Mock()
		response.__enter__ = Mock(return_value=response)
		response.__exit__ = Mock(return_value=False)
		response.headers = Message()
		response.headers['Content-Type'] = 'application/json'
		response.read.return_value = json.dumps(payload).encode('utf-8')
		return response

	def _dispatch(self, wait_ms):
		args = parser().parse_args([
			'listing-check', '--pane', '1', '--path', 'C:/fixture/large',
			'--count', '250000', '--wait', str(wait_ms),
		])
		return dispatch.dispatch(args, self.session, session_api.api, Mock())

	def test_timeout_then_snapshot_uses_compact_listing_endpoint(self):
		responses = [TimeoutError('request timed out'), self._response({
			'path': 'file:///C:/fixture/large', 'row_count': 250000,
			'samples': ['file:///C:/fixture/large/a.txt'],
		})]
		def urlopen(request, timeout):
			self.now[0] += 0.1
			response = responses.pop(0)
			if isinstance(response, BaseException):
				raise response
			return response
		with patch.object(session_api, 'urlopen', side_effect=urlopen) as mocked, \
			patch.object(listing_check.time, 'monotonic',
				side_effect=lambda: self.now[0]), \
			patch.object(listing_check.time, 'sleep',
				side_effect=lambda seconds: self.now.__setitem__(
					0, self.now[0] + seconds)):
			result = self._dispatch(1000)
		self.assertTrue(result['ready'])
		self.assertEqual(250000, result['row_count'])
		requests = [call.args[0] for call in mocked.call_args_list]
		self.assertEqual([
			'http://127.0.0.1:12345/v1/listing?pane=1',
			'http://127.0.0.1:12345/v1/listing?pane=1',
		], [request.full_url for request in requests])
		self.assertTrue(all(request.get_method() == 'GET' for request in requests))
		self.assertTrue(all(call.kwargs['timeout'] <= 1
			for call in mocked.call_args_list))

	def test_exhausted_budget_returns_structured_last_request_diagnostic(self):
		def urlopen(_request, timeout):
			self.now[0] += 0.6
			raise TimeoutError('request timed out')
		with patch.object(session_api, 'urlopen', side_effect=urlopen) as mocked, \
			patch.object(listing_check.time, 'monotonic',
				side_effect=lambda: self.now[0]), \
			patch.object(listing_check.time, 'sleep'):
			result = self._dispatch(500)
		self.assertFalse(result['ready'])
		self.assertEqual('timed_out', result['timeout_reason'])
		self.assertIsNone(result['path'])
		self.assertIsNone(result['row_count'])
		self.assertEqual('request timed out', result['last_request_error'])
		self.assertEqual(1, mocked.call_count)
		self.assertTrue(mocked.call_args.args[0].full_url.endswith(
			'/v1/listing?pane=1'))


if __name__ == '__main__':
	unittest.main()
