import sys
import types
import unittest
from pathlib import Path


DEMO_PLUGIN_ROOT = Path(__file__).parent / 'create_media' / 'DemoAccount'
sys.path.insert(0, str(DEMO_PLUGIN_ROOT))
# The plugin entry point imports fman Core and Qt at startup. These tests cover
# only the pure router, so provide its package path without loading that entry point.
demo_account_package = types.ModuleType('demo_account')
demo_account_package.__path__ = [str(DEMO_PLUGIN_ROOT / 'demo_account')]
sys.modules['demo_account'] = demo_account_package

from demo_account.fake_api import respond  # noqa: E402


_DESCRIBE_CHANGES = '/api/v1/describe-changes'
_DEMO_NAMES = ('旅.jpg', 'notes.txt', 'report.pdf', 'old.tmp')


class FakeApiTest(unittest.TestCase):
	def test_auth_routes_return_demo_account_data(self):
		cases = [
			('post', '/api/v1/auth/init', {'register_code', 'oauth_url'}),
			('post', '/api/v1/auth/callback', {'access_token', 'user'}),
			('post', '/api/v1/auth/refresh', {'access_token', 'user'}),
			('get', '/api/v1/auth/me', {'user'}),
			('get', '/api/v1/plugin-list', {'plugins'}),
		]
		for method, path, keys in cases:
			with self.subTest(path=path):
				status, data = respond(method, path, None)
				self.assertEqual(status, 200)
				self.assertTrue(keys <= data.keys())

	def test_missing_settings_return_404(self):
		status, data = respond(
			'get', '/api/v1/settings/Windows/key_bindings', None
		)
		self.assertEqual(status, 404)
		self.assertEqual(data, {})

	def test_settings_put_echoes_content_with_revision(self):
		content = [{'keys': 'Ctrl+A'}]
		status, data = respond(
			'put', '/api/v1/settings/Windows/key_bindings',
			{'base_revision': None, 'content': content}
		)
		self.assertEqual(status, 200)
		self.assertEqual(data['content'], content)
		self.assertEqual(data['revision'], 1)

	def test_unknown_path_is_unavailable(self):
		self.assertEqual(respond('get', '/api/v1/unexpected', None), (503, {}))

	def test_describe_changes_starts_pending_then_returns_mixed_operations(self):
		request_id = self._start_describe_changes(_DEMO_NAMES)
		result_path = f'{_DESCRIBE_CHANGES}/{request_id}'
		self.assertEqual(respond('get', result_path, None), (202, {'id': request_id}))
		result = self._get_described_changes(request_id)
		operations = result['operations']
		self.assertEqual(operations[:4], [
			{'type': 'rename', 'from': '旅.jpg', 'to': 'demo-旅.jpg',
			 'other_pane': False},
			{'type': 'copy', 'from': 'notes.txt', 'to': 'copies/notes.txt',
			 'other_pane': False},
			{'type': 'move', 'from': 'report.pdf', 'to': 'moved/report.pdf',
			 'other_pane': False},
			{'type': 'delete', 'from': 'old.tmp', 'to': None, 'other_pane': False},
		])
		invalid_target, unknown_source = operations[4:]
		self.assertIn(invalid_target['from'], _DEMO_NAMES)
		self.assertIn('..', invalid_target['to'].split('/'))
		self.assertNotIn(unknown_source['from'], _DEMO_NAMES)
		self.assertEqual(self._get_described_changes(request_id), result)

	def test_describe_changes_refine_restarts_polling_and_changes_the_answer(self):
		request_id = self._start_describe_changes(_DEMO_NAMES)
		result_path = f'{_DESCRIBE_CHANGES}/{request_id}'
		pending = (202, {'id': request_id})
		self.assertEqual(respond('get', result_path, None), pending)
		previous = self._get_described_changes(request_id)
		for message, target in (
			('use underscores instead', 'demo_旅.jpg'),
			('also include a number', 'demo_2_旅.jpg'),
		):
			with self.subTest(message=message):
				self.assertEqual(
					respond('post', result_path + '/messages', {'message': message}),
					pending
				)
				self.assertEqual(respond('get', result_path, None), pending)
				refined = self._get_described_changes(request_id)
				self.assertNotEqual(refined['operations'], previous['operations'])
				self.assertEqual(refined['operations'][0]['from'], _DEMO_NAMES[0])
				self.assertEqual(refined['operations'][0]['to'], target)
				previous = refined

	def test_describe_changes_keeps_selections_separate(self):
		first_id = self._start_describe_changes(_DEMO_NAMES)
		second_id = self._start_describe_changes(('not-selected.txt',))
		self.assertNotEqual(first_id, second_id)
		for request_id, name in ((first_id, _DEMO_NAMES[0]),
								 (second_id, 'not-selected.txt')):
			with self.subTest(request_id=request_id):
				result_path = f'{_DESCRIBE_CHANGES}/{request_id}'
				self.assertEqual(
					respond('get', result_path, None), (202, {'id': request_id})
				)
				operations = self._get_described_changes(request_id)['operations']
				self.assertEqual(operations[0]['from'], name)
				self.assertNotEqual(operations[-1]['from'], name)

	def _start_describe_changes(self, names: tuple[str, ...]) -> int:
		status, body = respond('post', _DESCRIBE_CHANGES, {
			'message': 'Organize these files',
			'current_time': '2026-12-26 14:03:11',
			'folder_name': 'example',
			'other_folder_name': None,
			'items': [
				{'name': name, 'is_directory': False, 'size_bytes': None,
				 'modified_at': None}
				for name in names
			],
		})
		self.assertEqual(status, 202)
		self.assertIsInstance(body['id'], int)
		self.assertGreater(body['id'], 0)
		return body['id']

	def _get_described_changes(self, request_id: int) -> dict:
		status, body = respond('get', f'{_DESCRIBE_CHANGES}/{request_id}', None)
		self.assertEqual(status, 200)
		self.assertEqual(body['id'], request_id)
		self.assertIsNone(body['message'])
		return body


if __name__ == '__main__':
	unittest.main()
