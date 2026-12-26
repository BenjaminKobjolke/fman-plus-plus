"""In-memory HTTP responses for the demo-only fman account plugin."""

import json
from dataclasses import dataclass
from threading import Lock


_API_PREFIX = '/api/v1'
DEMO_TOKEN = 'demo-token'
_DEMO_USER = {'email': 'ada@example.com'}
_SETTINGS_UPDATED_AT = '2026-01-01T00:00:00+00:00'
_DESCRIBE_CHANGES_ROUTE = 'describe-changes'
_DESCRIBE_REQUEST_LOCK = Lock()


@dataclass
class _DescribeChangesRequest:
	"""Keep the selection and polling state for one demo request."""

	id: int
	names: tuple[str, ...]
	pending: bool = True
	revision: int = 0

	def poll(self) -> tuple[int, dict[str, object]]:
		if self.pending:
			self.pending = False
			return 202, {'id': self.id}
		return 200, {
			'id': self.id,
			'message': None,
			'operations': self._operations(),
		}

	def refine(self) -> tuple[int, dict[str, object]]:
		self.revision += 1
		self.pending = True
		return 202, {'id': self.id}

	def _operations(self) -> list[dict[str, object]]:
		rename_prefix = 'demo-'
		if self.revision == 1:
			rename_prefix = 'demo_'
		elif self.revision > 1:
			rename_prefix = f'demo_{self.revision}_'
		targets = (
			('rename', rename_prefix),
			('copy', 'copies/'),
			('move', 'moved/'),
			('delete', None),
		)
		operations = [
			_operation(kind, name, prefix + name if prefix is not None else None)
			for name, (kind, prefix) in zip(self.names, targets)
		]
		unknown_name = 'not-selected.txt'
		while unknown_name in self.names:
			unknown_name += '-'
		operations.append(_operation('copy', self.names[0], '../' + self.names[0]))
		operations.append(_operation('delete', unknown_name, None))
		return operations


_describe_requests: dict[str, _DescribeChangesRequest] = {}


def respond(method: str, path: str, body: object) -> tuple[int, dict[str, object]]:
	"""Return an HTTP status and JSON body for one supported fake API route."""
	method = method.lower()
	if not path.startswith(_API_PREFIX + '/'):
		return 503, {}

	route = path[len(_API_PREFIX):]
	if method == 'post' and route == '/auth/init':
		return 200, {'register_code': 'demo', 'oauth_url': 'about:blank'}
	if method == 'post' and route in ('/auth/callback', '/auth/refresh'):
		return 200, {'access_token': DEMO_TOKEN, 'user': _DEMO_USER.copy()}
	if method == 'get' and route == '/auth/me':
		return 200, {
			'user': {'name': 'Ada Demo', 'email': 'ada@example.com'}
		}
	if method == 'get' and route == '/plugin-list':
		return 200, {'plugins': []}

	parts = route.split('/')
	if parts[1] == _DESCRIBE_CHANGES_ROUTE:
		with _DESCRIBE_REQUEST_LOCK:
			return _respond_describe_changes(method, parts[2:], body)

	if len(parts) == 4 and parts[:2] == ['', 'settings']:
		if method == 'get':
			return 404, {}
		if method == 'put' and isinstance(body, dict) and 'content' in body:
			return 200, {
				'os': parts[2],
				'kind': parts[3],
				'revision': 1,
				'content': body['content'],
				'updated_at': _SETTINGS_UPDATED_AT,
			}

	return 503, {}


def _respond_describe_changes(
	method: str, parts: list[str], body: object
) -> tuple[int, dict[str, object]]:
	if not parts:
		if method != 'post':
			return 503, {}
		names = _item_names(body)
		if not names:
			return 422, {'message': 'Choose at least one file.'}
		request_id = len(_describe_requests) + 1
		_describe_requests[str(request_id)] = _DescribeChangesRequest(request_id, names)
		return 202, {'id': request_id}

	request = _describe_requests.get(parts[0])
	if request is None:
		return 404, {}
	if method == 'get' and len(parts) == 1:
		return request.poll()
	if method == 'post' and parts[1:] == ['messages']:
		message = body.get('message') if isinstance(body, dict) else None
		if not isinstance(message, str) or not message.strip():
			return 422, {'message': 'Enter a refinement message.'}
		return request.refine()
	return 503, {}


def _item_names(body: object) -> tuple[str, ...]:
	items = body.get('items') if isinstance(body, dict) else None
	if not isinstance(items, list):
		return ()
	names = []
	for item in items:
		name = item.get('name') if isinstance(item, dict) else None
		if not isinstance(name, str) or not name:
			return ()
		names.append(name)
	return tuple(names)


def _operation(kind: str, name: str, target: str | None) -> dict[str, object]:
	return {'type': kind, 'from': name, 'to': target, 'other_pane': False}


class FakeResponse:
	"""Small requests.Response substitute used by the demo account plugin."""

	def __init__(self, status_code, data):
		self.status_code = status_code
		self._data = data
		self.text = json.dumps(data)

	def json(self):
		return self._data
