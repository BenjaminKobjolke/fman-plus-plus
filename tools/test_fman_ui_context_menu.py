"""Exercise the menu commands through driver parsing, fencing and transport."""

from contextlib import redirect_stdout
from email.message import Message
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
import session_api
from session_reaper import SESSION_FILE
from session_select import CURRENT_FILE


_SESSION_ID = 'a' * 32
_MENU_ID = ' menu:opaque '
_ACTION_ID = 'action:opaque/1'
_CHOOSE = ('choose-context-menu', '--menu-id', _MENU_ID, '--action-id', _ACTION_ID)
_MENU_PATH = '/v1/context-menu'
_CHOOSE_PATH = '/v1/context-menu/choose'


class ContextMenuDriverTest(TestCase):
	def setUp(self) -> None:
		temp = TemporaryDirectory()
		self.addCleanup(temp.cleanup)
		self.root = Path(temp.name).resolve()
		session_root = self.root / _SESSION_ID
		session_root.mkdir()
		token_path = session_root / 'token'
		token_path.write_text('fixture-token', encoding='utf-8')
		left, right = session_root / 'left', session_root / 'right'
		self.state = {'panes': [{'path': left.as_uri()}, {'path': right.as_uri()}]}
		session = {
			'session_id': _SESSION_ID, 'port': 12345, 'token_path': str(token_path),
			'profile': str(session_root / 'profile'), 'left': str(left),
			'right': str(right),
		}
		(session_root / SESSION_FILE).write_text(json.dumps(session), encoding='utf-8')
		(self.root / CURRENT_FILE).write_text(
			json.dumps({'session_id': 'b' * 32, 'port': 12346}), encoding='utf-8')
		self.requests: list[Request] = []
		self.snapshot = {'menu_id': _MENU_ID, 'actions': [
			{'action_id': _ACTION_ID, 'caption': 'Rename', 'path': ['Rename'],
				'enabled': True, 'visible': True},
		]}
		self.responses = {
			'/v1/state': self.state,
			_MENU_PATH: self.snapshot,
			_CHOOSE_PATH: {'ok': True},
		}
		self.enterContext(patch.object(fman_ui, '_root', return_value=self.root))
		self.settle = self.enterContext(patch.object(fman_ui, '_settle'))
		self.enterContext(patch.object(session_api, 'urlopen', side_effect=self._open))

	def test_inspection_is_read_only_and_forwards_the_snapshot(self) -> None:
		self.assertEqual((0, self.snapshot), self._run('context-menu'))
		(request,) = self.requests
		self._assert_request(request, 'GET', _MENU_PATH)
		self.assertIsNone(request.data)
		self.settle.assert_not_called()

	def test_choice_is_fenced_and_passes_identifiers_to_the_named_session(self) -> None:
		self.assertEqual((0, {'ok': True}), self._run(*_CHOOSE))
		state, choose = self.requests
		self._assert_request(state, 'GET', '/v1/state')
		self._assert_request(choose, 'POST', _CHOOSE_PATH)
		self.assertEqual({'menu_id': _MENU_ID, 'action_id': _ACTION_ID},
			json.loads(choose.data))

	def test_choice_refuses_outside_panes_without_posting(self) -> None:
		self.state['panes'][1]['path'] = self.root.as_uri()
		code, result = self._run(*_CHOOSE)
		self.assertEqual(1, code)
		self.assertIn('outside the session fixtures', result['error'])
		(request,) = self.requests
		self._assert_request(request, 'GET', '/v1/state')

	def test_conflict_prints_one_json_error_and_does_not_retry_choice(self) -> None:
		message = 'The context menu snapshot is stale. Read the menu again.'
		self.responses[_CHOOSE_PATH] = HTTPError(
			_CHOOSE_PATH, 409, 'Conflict', Message(),
			BytesIO(json.dumps({'error': message}).encode('utf-8')))
		self.assertEqual((1, {'error': message}), self._run(*_CHOOSE))
		state, choose = self.requests
		self._assert_request(state, 'GET', '/v1/state')
		self._assert_request(choose, 'POST', _CHOOSE_PATH)
		self.settle.assert_not_called()

	def test_invalid_arguments_print_a_json_error_without_contacting_fman(self) -> None:
		for argv in (_CHOOSE[:3], (*_CHOOSE[:4], '  '), ('context-menu', '--extra')):
			with self.subTest(argv=argv):
				code, result = self._run(*argv)
				self.assertEqual(1, code)
				self.assertTrue(result['error'])
		self.assertEqual([], self.requests)

	def _run(self, *args: str) -> tuple[int, dict]:
		with redirect_stdout(StringIO()) as output:
			code = fman_ui.main([*args, '--session', _SESSION_ID])
		return code, json.loads(output.getvalue())

	def _open(self, request: Request, *, timeout: float) -> BytesIO:
		self.requests.append(request)
		payload = self.responses[request.selector]
		if isinstance(payload, HTTPError):
			raise payload
		response = BytesIO(json.dumps(payload).encode('utf-8'))
		response.headers = Message()
		response.headers['Content-Type'] = 'application/json'
		return response

	def _assert_request(self, request: Request, method: str, path: str) -> None:
		self.assertEqual('http://127.0.0.1:12345' + path, request.full_url)
		self.assertEqual(method, request.get_method())
		self.assertEqual('Bearer fixture-token', request.get_header('Authorization'))
