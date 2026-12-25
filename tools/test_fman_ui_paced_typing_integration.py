"""Exercise the paced command through the CLI and session HTTP transport."""

from contextlib import redirect_stdout
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch
from urllib.response import addinfourl

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
import session_api
import session_select
from parser import parser


_SESSION_ID = 'a' * 32
_OTHER_ID = 'b' * 32


class PacedTypingIntegrationTest(TestCase):
	def setUp(self):
		temp = TemporaryDirectory()
		self.addCleanup(temp.cleanup)
		self.root = Path(temp.name).resolve()
		self.session = self._session(_SESSION_ID, 12345)
		other = self._session(_OTHER_ID, 23456)
		(self.root / session_select.CURRENT_FILE).write_text(
			json.dumps(other), encoding='utf-8')
		self.calls = []
		self.state = {'panes': [
			{'path': Path(self.session['left']).as_uri()},
			{'path': Path(self.session['right']).as_uri()},
		]}

	def _session(self, session_id, port):
		root = self.root / session_id
		root.mkdir()
		token_path = root / 'token'
		token_path.write_text('fixture-' + session_id[0], encoding='utf-8')
		session = {
			'session_id': session_id, 'port': port, 'token_path': str(token_path),
			'profile': str(root / 'profile'), 'left': str(root / 'left'),
			'right': str(root / 'right'),
		}
		(root / session_select.SESSION_FILE).write_text(
			json.dumps(session), encoding='utf-8')
		return session

	def _transport(self, request, *, timeout):
		payload = json.loads(request.data) if request.data is not None else None
		self.calls.append((request.get_method(), request.selector, payload))
		self.assertEqual('127.0.0.1:12345', request.host)
		self.assertEqual('Bearer fixture-a', request.get_header('Authorization'))
		self.assertEqual(session_api.DEFAULT_REQUEST_TIMEOUT, timeout)
		responses = {
			'/v1/state': self.state,
			'/v1/dialog': {'dialog': None},
			'/v1/files?pane=0': {'pane': 0, 'files': ['file://fixture/file.txt']},
			'/v1/keys': {'ok': True},
		}
		headers = Message()
		headers['Content-Type'] = 'application/json'
		body = BytesIO(json.dumps(responses[request.selector]).encode('utf-8'))
		return addinfourl(body, headers, request.full_url, 200)

	def _invoke(self, *args):
		output = StringIO()
		with patch.object(fman_ui, '_root', return_value=self.root), \
				patch.object(fman_ui, '_settle', autospec=True) as settle, \
				patch.object(session_api, 'urlopen', side_effect=self._transport), \
				redirect_stdout(output):
			exit_code = fman_ui.main([*args, '--session', _SESSION_ID])
		return exit_code, json.loads(output.getvalue()), settle

	def test_explicit_session_and_full_pane_evidence(self):
		code, report, settle = self._invoke(
			'type-paced', 'éç', '--target', 'pane', '--interval', '1',
			'--settle', '0')

		self.assertEqual(0, code, report)
		self.assertEqual(_SESSION_ID, report['session_id'])
		self.assertEqual(['é', 'éç'], [row['text_sent'] for row in report['letters']])
		self.assertEqual(['file://fixture/file.txt'],
			report['final_observation']['files'])
		self.assertEqual(('GET', '/v1/state', None), self.calls[0])
		self.assertEqual([
			('POST', '/v1/keys', {'text': 'é'}),
			('POST', '/v1/keys', {'text': 'ç'}),
		], [call for call in self.calls if call[0] == 'POST'])
		self.assertEqual(4,
			self.calls.count(('GET', '/v1/files?pane=0', None)))
		settle.assert_not_called()

	def test_fence_rejects_an_outside_pane_before_input(self):
		self.state['panes'][1]['path'] = (self.root / 'outside').as_uri()
		code, result, settle = self._invoke('type-paced', 'x', '--target', 'pane')

		self.assertEqual(1, code)
		self.assertIn('outside the session fixtures', result['error'])
		self.assertEqual([('GET', '/v1/state', None)], self.calls)
		settle.assert_not_called()

	def test_bulk_type_sends_once_and_uses_ordinary_settle(self):
		code, result, settle = self._invoke('type', 'éç')

		self.assertEqual(0, code)
		self.assertEqual({'ok': True}, result)
		self.assertEqual([
			('GET', '/v1/state', None), ('POST', '/v1/keys', {'text': 'éç'}),
		], self.calls)
		settle.assert_called_once_with(500)

	def test_parser_requires_target_and_session_and_uses_planned_defaults(self):
		base = ['type-paced', 'text']
		target = ['--target', 'popup']
		session = ['--session', _SESSION_ID]
		args = parser().parse_args([*base, *target, *session])
		self.assertEqual(('popup', 100, 1000), (args.target, args.interval,
			args.settle))
		for options in (target, session, [*target, *session, '--interval', '0'],
			[*target, *session, '--settle', '10001'],
		):
			with self.subTest(options=options), patch('sys.stderr'), \
					self.assertRaises(SystemExit) as raised:
				parser().parse_args([*base, *options])
			self.assertEqual(2, raised.exception.code)

	def test_duration_limit_uses_cli_error_path_and_never_sends_input(self):
		code, result, settle = self._invoke(
			'type-paced', '1234567', '--target', 'pane', '--interval', '10000')

		self.assertEqual(1, code)
		self.assertIn('60000', result['error'])
		self.assertFalse(any(method == 'POST' for method, _, _ in self.calls))
		settle.assert_not_called()


if __name__ == '__main__':
	main()
