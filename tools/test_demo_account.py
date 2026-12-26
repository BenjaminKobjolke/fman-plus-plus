import json
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
from unittest.mock import patch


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
_DEMO_SETTINGS = '/api/v1/settings/Windows/command_keywords'
_PLUGIN_LIST = '/api/v1/plugin-list'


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


class SyncFixtureTest(unittest.TestCase):
	def setUp(self) -> None:
		from demo_account.sync_fixture import SyncFixture

		self.fixture = SyncFixture()
		self.addCleanup(self.fixture.close)

	def test_settings_are_retained_by_value_and_revision(self):
		self.assertEqual((404, {}), self.fixture.respond('get', _DEMO_SETTINGS, None))
		content = {'copy': ['example']}
		status, first = self.fixture.respond(
			'put', _DEMO_SETTINGS, {'content': content, 'base_revision': None},
		)
		self.assertEqual(200, status)
		self.assertEqual(1, first['revision'])
		content['copy'].append('request mutation')
		first['content']['copy'].append('response mutation')
		_, stored = self.fixture.respond('get', _DEMO_SETTINGS, None)
		self.assertEqual({'copy': ['example']}, stored['content'])
		self.assertEqual(1, stored['revision'])
		_, second = self.fixture.respond(
			'put', _DEMO_SETTINGS, {'content': {}, 'base_revision': 1},
		)
		self.assertEqual(2, second['revision'])
		self.assertEqual(
			(409, {'current': second}),
			self.fixture.respond(
				'put', _DEMO_SETTINGS, {'content': ['stale'], 'base_revision': 1},
			),
		)
		self.assertEqual(
			(200, second), self.fixture.respond('get', _DEMO_SETTINGS, None),
		)

	def test_gate_only_holds_one_matching_request(self):
		from demo_account.sync_fixture import SyncRequest

		gate = self.fixture.arm(SyncRequest.SETTINGS)
		self.assertEqual(
			(200, {'plugins': []}), self.fixture.respond('get', _PLUGIN_LIST, None)
		)
		self.assertFalse(gate.entered)
		worker = self._start_worker()
		self.assertTrue(gate.wait_until_entered(1))
		self.assertTrue(worker.is_alive())
		self.assertEqual((404, {}), self.fixture.respond('get', _DEMO_SETTINGS, None))
		gate.release()
		worker.join(1)
		self.assertFalse(worker.is_alive())
		self.assertEqual([(404, {})], self.responses)

	def test_close_releases_a_waiting_worker(self):
		from demo_account.sync_fixture import SyncRequest

		gate = self.fixture.arm(SyncRequest.SETTINGS)
		worker = self._start_worker()
		self.assertTrue(gate.wait_until_entered(1))
		self.fixture.close()
		worker.join(1)
		self.assertFalse(worker.is_alive())
		self.assertEqual([(503, {})], self.responses)

	def test_plugin_gate_ignores_requests_for_individual_plugins(self):
		from demo_account.sync_fixture import SyncRequest

		gate = self.fixture.arm(SyncRequest.PLUGINS)
		path = _PLUGIN_LIST + '/Example'
		entry = {'name': 'Example', 'version': '1'}
		self.assertEqual((503, {}), self.fixture.respond('get', path, None))
		self.assertEqual((200, entry), self.fixture.respond('put', path, entry))
		self.assertFalse(gate.entered)
		gate.release()
		self.assertEqual(
			(200, {'plugins': [entry]}),
			self.fixture.respond('get', _PLUGIN_LIST, None),
		)
		self.assertEqual((204, {}), self.fixture.respond('delete', path, None))
		self.assertEqual(
			(200, {'plugins': []}), self.fixture.respond('get', _PLUGIN_LIST, None),
		)

	def test_timeout_does_not_return_a_success_response(self):
		from demo_account.sync_fixture import SyncRequest

		gate = self.fixture.arm(SyncRequest.SETTINGS, timeout_s=0.01)
		status, _ = self.fixture.respond('get', _DEMO_SETTINGS, None)
		self.assertEqual(503, status)
		self.assertTrue(gate.entered)

	def _start_worker(self) -> Thread:
		self.responses = []
		worker = Thread(target=lambda: self.responses.append(
			self.fixture.respond('get', _DEMO_SETTINGS, None)
		), daemon=True)
		worker.start()
		return worker


class StoredSyncFixtureTest(unittest.TestCase):
	def setUp(self) -> None:
		from demo_account.driver_sync_names import SYNC_DIRECTORY, SYNC_DOCUMENTS_FILE

		directory = TemporaryDirectory()
		self.addCleanup(directory.cleanup)
		self.profile = Path(directory.name) / 'profile'
		self.profile.mkdir()
		self.document_path = self.profile / SYNC_DIRECTORY / SYNC_DOCUMENTS_FILE

	def test_reopen_preserves_concurrent_settings_and_plugin_writes(self):
		fixture = self._open_fixture()
		entry = {'name': 'Example plugin', 'version': '1'}
		plugin_path = _PLUGIN_LIST + '/Example%20plugin'
		start = Barrier(2, timeout=2)

		def put(path: str, data: dict) -> tuple:
			start.wait()
			return fixture.respond('put', path, data)

		content = {'copy': ['example']}
		with ThreadPoolExecutor(max_workers=2) as workers:
			settings = workers.submit(
				put, _DEMO_SETTINGS, {'content': content, 'base_revision': None},
			)
			plugin = workers.submit(put, plugin_path, entry)
			status, saved = settings.result(timeout=3)
			self.assertEqual(200, status)
			self.assertEqual((200, entry), plugin.result(timeout=3))
		fixture.close()

		reopened = self._open_fixture()
		self.assertEqual((200, saved), reopened.respond('get', _DEMO_SETTINGS, None))
		self.assertEqual(
			(200, {'plugins': [entry]}),
			reopened.respond('get', _PLUGIN_LIST, None),
		)
		status, updated = reopened.respond(
			'put', _DEMO_SETTINGS, {'content': {}, 'base_revision': saved['revision']},
		)
		self.assertEqual(200, status)
		self.assertEqual(2, updated['revision'])
		self.assertEqual((204, {}), reopened.respond('delete', plugin_path, None))
		reopened.close()

		after_delete = self._open_fixture()
		self.assertEqual(
			(200, {'plugins': []}), after_delete.respond('get', _PLUGIN_LIST, None),
		)
		self.assertEqual(
			(200, updated), after_delete.respond('get', _DEMO_SETTINGS, None),
		)

	def test_refuses_damaged_or_foreign_session_documents(self):
		fixture = self._open_fixture()
		fixture.respond('put', _DEMO_SETTINGS, {'content': {}, 'base_revision': None})
		fixture.close()
		saved = self.document_path.read_bytes()
		with self.assertRaisesRegex(ValueError, 'session'):
			self._open_fixture('other-session')
		self.assertEqual(saved, self.document_path.read_bytes())

		data = json.loads(saved)
		settings = data['settings'][_DEMO_SETTINGS]
		for damaged in (
			'{',
			json.dumps({**data, 'settings': []}),
			json.dumps({**data, 'settings': {
				_DEMO_SETTINGS: {**settings, 'revision': True},
			}}),
			json.dumps({**data, 'settings': {
				_DEMO_SETTINGS: {**settings, 'content': [float('nan')]},
			}}),
			json.dumps({**data, 'plugins': {'Example': {'name': 'Other'}}}),
		):
			with self.subTest(damaged=damaged):
				self.document_path.write_text(damaged, encoding='utf-8')
				with self.assertRaises(ValueError):
					self._open_fixture()
				self.assertEqual(damaged, self.document_path.read_text('utf-8'))

	def test_write_refuses_to_replace_a_damaged_document(self):
		fixture = self._open_fixture()
		fixture.respond('put', _DEMO_SETTINGS, {'content': {}, 'base_revision': None})
		self.document_path.write_text('{', encoding='utf-8')
		with self.assertRaises(ValueError):
			fixture.respond('delete', _PLUGIN_LIST + '/Example', None)
		self.assertEqual('{', self.document_path.read_text('utf-8'))

	def test_failed_replace_preserves_the_previous_settings(self):
		fixture = self._open_fixture()
		_, saved = fixture.respond(
			'put', _DEMO_SETTINGS, {'content': {}, 'base_revision': None},
		)
		with patch.object(Path, 'replace', autospec=True, side_effect=PermissionError):
			with self.assertRaises(PermissionError):
				fixture.respond(
					'put', _DEMO_SETTINGS, {'content': ['new'], 'base_revision': 1},
				)
		self.assertEqual(
			[self.document_path], list(self.document_path.parent.iterdir()),
		)
		self.assertEqual((200, saved), fixture.respond('get', _DEMO_SETTINGS, None))
		fixture.close()
		self.assertEqual(
			(200, saved), self._open_fixture().respond('get', _DEMO_SETTINGS, None),
		)

	def test_hold_provider_runs_only_for_sync_reads(self):
		from demo_account.sync_fixture import SyncFixture, SyncRequest

		held = []

		def hold(request: SyncRequest) -> bool:
			held.append(request)
			return request is SyncRequest.PLUGINS

		fixture = SyncFixture(hold_provider=hold)
		self.addCleanup(fixture.close)
		fixture.respond('get', '/api/v1/auth/me', None)
		fixture.respond('get', _PLUGIN_LIST + '/Example', None)
		fixture.respond('put', _DEMO_SETTINGS, {'content': {}, 'base_revision': None})
		self.assertEqual((503, {}), fixture.respond('get', _DEMO_SETTINGS, None))
		self.assertEqual(
			(200, {'plugins': []}), fixture.respond('get', _PLUGIN_LIST, None),
		)
		self.assertEqual([SyncRequest.SETTINGS, SyncRequest.PLUGINS], held)

	def _open_fixture(self, session_id: str = 'fixture-session'):
		from demo_account.driver_sync_store import SyncDocumentStore
		from demo_account.sync_fixture import SyncFixture

		store = SyncDocumentStore(self.profile, session_id)
		fixture = SyncFixture(document_store=store)
		self.addCleanup(fixture.close)
		return fixture


if __name__ == '__main__':
	unittest.main()
