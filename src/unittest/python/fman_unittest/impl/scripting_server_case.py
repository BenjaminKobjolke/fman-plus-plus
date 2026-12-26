"""Run a scripting server on a free port and send it HTTP requests."""

from dataclasses import replace
import json
from unittest import TestCase
from unittest.mock import MagicMock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fman.impl.scripting.actions import ScriptingActions
from fman.impl.scripting.config import ScriptingApiConfig
from fman.impl.scripting.server import ScriptingServer


class Settings:
	def __init__(self, values):
		self._values = values

	def get(self, key, default):
		return self._values.get(key, default)


class ScriptingServerCase(TestCase):
	TOKEN = 'secret-token'

	def setUp(self):
		config = replace(
			ScriptingApiConfig.from_settings(Settings({})),
			port=0,
		)
		self.actions = MagicMock(spec=ScriptingActions)
		self.actions.get_state.return_value = {'active_pane': 0, 'panes': []}
		self.actions.get_commands.return_value = {
			'pane': ['open_directory'],
			'application': [],
			'allowed': ['open_directory'],
		}
		self.server = ScriptingServer(config, self.TOKEN, self.actions)
		self.server.start()
		self.base_url = 'http://127.0.0.1:%s' % self.server.port

	def tearDown(self):
		self.server.stop()

	def _request(self, method, path, payload=None, token=TOKEN, headers=None):
		return self._request_at(self.base_url, method, path, payload, token, headers)

	def _request_at(
		self, base_url, method, path, payload=None, token=TOKEN, headers=None,
	):
		body = None if payload is None else json.dumps(payload).encode('utf-8')
		request_headers = self._headers(token)
		request_headers.update(headers or {})
		request = Request(
			base_url + path, data=body, headers=request_headers,
			method=method,
		)
		with urlopen(request, timeout=3) as response:
			return json.loads(response.read().decode('utf-8'))

	def _request_error(self, method, path, payload=None, token=TOKEN, headers=None):
		return self._request_error_at(
			self.base_url, method, path, payload, token, headers,
		)

	def _request_error_at(
		self, base_url, method, path, payload=None, token=TOKEN, headers=None,
	):
		body = None if payload is None else json.dumps(payload).encode('utf-8')
		request_headers = self._headers(token)
		request_headers.update(headers or {})
		request = Request(
			base_url + path, data=body, headers=request_headers,
			method=method,
		)
		with self.assertRaises(HTTPError) as caught:
			urlopen(request, timeout=3)
		with caught.exception as response:
			return response.code

	def _raw_error(self, method, path, body):
		request = Request(
			self.base_url + path, data=body, headers=self._headers(), method=method,
		)
		with self.assertRaises(HTTPError) as caught:
			urlopen(request, timeout=3)
		return caught.exception.code

	def _headers(self, token=TOKEN):
		headers = {}
		if token is not None:
			headers['Authorization'] = 'Bearer ' + token
		return headers

	def _binary_at(self, base_url, path):
		request = Request(base_url + path, headers=self._headers())
		with urlopen(request, timeout=3) as response:
			return (
				response.status, response.headers.get('Content-Type'), response.read(),
			)
