from core.described_changes import (
	ChangeOperation, ChangeOperationType, DescribeChangesRequest, DescribedChanges,
	DescribedItem
)
from core.fman_api import (
	AccountInfo, FmanApiAuthError, FmanApiClient, FmanApiConflictError,
	FmanApiError, SyncedSettingsDocument,
)
from core.plugin_list import PluginListEntry, PluginOs, PluginSource
from unittest import TestCase
from unittest.mock import Mock

import hashlib


class FmanApiClientTest(TestCase):
	def setUp(self):
		self.session = Mock()
		self.client = FmanApiClient('access-token', session=self.session)

	def test_me_sends_bearer_header_and_parses_account_info(self):
		self.session.get.return_value = _response({'user': {
			'email': 'person@example.com', 'name': 'Person'
		}})

		self.assertEqual(
			AccountInfo('person@example.com', 'Person'), self.client.me()
		)
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/auth/me',
			headers={'Authorization': 'Bearer access-token'}, timeout=30
		)

	def test_me_rejects_response_without_user(self):
		self.session.get.return_value = _response({})

		with self.assertRaisesRegex(FmanApiError, 'Invalid auth me response'):
			self.client.me()

	def test_me_rejects_non_string_account_fields(self):
		for field in ('email', 'name'):
			with self.subTest(field=field):
				self.session.get.return_value = _response({
					'user': {
						'email': 'person@example.com', 'name': 'Person', field: 123
					}
				})

				with self.assertRaisesRegex(FmanApiError, 'Invalid auth me response'):
					self.client.me()

	def test_sends_bearer_header_and_parses_complete_plugin_list(self):
		self.session.get.return_value = _response({
			'plugins': [_entry_json()], 'total': 1, 'limit': 200, 'offset': 0
		})
		entries = self.client.get_plugin_list()
		self.assertEqual((_entry(),), entries)
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/plugin-list',
			params={'limit': 200}, headers={'Authorization': 'Bearer access-token'},
			timeout=30
		)

	def test_skips_unknown_plugin_source_and_keeps_supported_entries(self):
		valid = _entry_json()
		unknown = dict(valid, name='Future', source='future-host')
		self.session.get.return_value = _response({'plugins': [unknown, valid]})
		self.assertEqual((_entry(),), self.client.get_plugin_list())

	def test_put_plugin_sends_entry_json_and_returns_typed_entry(self):
		self.session.put.return_value = _response(_entry_json())
		self.assertEqual(_entry(), self.client.put_plugin(_entry()))
		self.session.put.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/plugin-list/Example',
			json=_entry().to_json(), headers={'Authorization': 'Bearer access-token'},
			timeout=30
		)

	def test_delete_plugin_accepts_no_content(self):
		self.session.delete.return_value = _response(None, status_code=204)
		self.client.delete_plugin('Example')
		self.session.delete.assert_called_once()

	def test_unauthorized_response_raises_auth_error(self):
		self.session.get.return_value = _response(
			{'message': 'expired'}, status_code=401
		)
		with self.assertRaises(FmanApiAuthError):
			self.client.get_plugin_list()

	def test_other_error_response_raises_api_error(self):
		self.session.get.return_value = _response(
			{'message': 'server error'}, status_code=500
		)
		with self.assertRaisesRegex(FmanApiError, '^fman API returned HTTP 500:'):
			self.client.get_plugin_list()

	def test_download_release_checks_sha256(self):
		contents = b'zip bytes'
		response = _response(None, content=contents, headers={
			'X-Content-SHA256': hashlib.sha256(contents).hexdigest()
		})
		self.session.get.return_value = response
		self.assertEqual(contents, self.client.download_release('Example', 'v1.0'))
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/plugins/Example/releases/v1.0/download',
			headers={}, timeout=30
		)

	def test_download_release_rejects_sha256_mismatch(self):
		self.session.get.return_value = _response(None, content=b'zip bytes', headers={
			'X-Content-SHA256': '0' * 64
		})
		with self.assertRaises(FmanApiError):
			self.client.download_release('Example', 'v1.0')

	def test_search_catalog_passes_query_and_limit(self):
		self.session.get.return_value = _response({'plugins': [{
			'name': 'Example', 'description': 'An example plugin'
		}], 'total': 1})
		plugins = self.client.search_catalog('exam', limit=7)
		self.assertEqual('Example', plugins[0].name)
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/plugins',
			params={'q': 'exam', 'limit': 7},
			headers={}, timeout=30
		)

	def test_search_github_plugins_skips_rows_that_are_not_safe_to_install(self):
		row = {
			'repo': 'someone/Plugin', 'description': None, 'stars': 3,
			'ref': 'v1.0', 'commit_sha': 'a1' * 20
		}
		self.session.get.return_value = _response({'github_plugins': [
			row, {**row, 'repo': 'someone/..'}, {**row, 'repo': 'a/b/c'},
			{**row, 'commit_sha': 'main'}, {**row, 'stars': '3'}, 'text', {}
		]})

		plugins = self.client.search_github_plugins('exam')

		self.assertEqual(['someone/Plugin'], [plugin.repo for plugin in plugins])
		self.assertEqual('', plugins[0].description)
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/github-plugins',
			params={'q': 'exam', 'limit': 200}, headers={}, timeout=30
		)

	def test_search_github_plugins_rejects_another_response(self):
		self.session.get.return_value = _response({'plugins': []})
		with self.assertRaises(FmanApiError):
			self.client.search_github_plugins('')

	def test_get_github_plugin_returns_details_or_none(self):
		self.session.get.return_value = _response({
			'repo': 'someone/Plugin', 'description': 'Short', 'stars': 3,
			'ref': 'v1.0', 'commit_sha': 'a1' * 20, 'long_description': '# Long'
		})
		plugin = self.client.get_github_plugin('someone/Plugin')
		self.assertEqual('# Long', plugin.long_description)
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/github-plugins/someone/Plugin',
			headers={}, timeout=30
		)

		self.session.get.return_value = _response(None, status_code=404)
		self.assertIsNone(self.client.get_github_plugin('someone/Unknown'))

		self.session.get.return_value = _response({'repo': 'someone/Plugin'})
		with self.assertRaises(FmanApiError):
			self.client.get_github_plugin('someone/Plugin')

	def test_get_catalog_releases_parses_versions_without_authentication(self):
		self.session.get.return_value = _response({'releases': [
			{'version': '2.0'}, {'version': '1.0'}
		]})

		self.assertEqual(('2.0', '1.0'), tuple(
			release.version for release in self.client.get_catalog_releases('Example')
		))
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/plugins/Example/releases',
			headers={}, timeout=30
		)

	def test_catalog_plugin_url_uses_configured_api_base_url(self):
		client = FmanApiClient(
			base_url='https://api.example.test/', session=self.session
		)

		self.assertEqual(
			'https://api.example.test/api/v1/plugins/Example%20Plugin',
			client.catalog_plugin_url('Example Plugin')
		)

	def test_get_settings_sends_bearer_header_and_parses_document(self):
		self.session.get.return_value = _response(_settings_json())

		self.assertEqual(
			_settings_document(), self.client.get_settings('Windows', 'key_bindings')
		)
		self.session.get.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/settings/Windows/key_bindings',
			headers={'Authorization': 'Bearer access-token'}, timeout=30
		)

	def test_get_settings_returns_none_for_404(self):
		self.session.get.return_value = _response(
			{'message': 'not found'}, status_code=404
		)

		self.assertIsNone(self.client.get_settings('Windows', 'key_bindings'))

	def test_put_settings_sends_base_revision_and_content(self):
		self.session.put.return_value = _response(_settings_json())

		self.assertEqual(
			_settings_document(),
			self.client.put_settings('Windows', 'key_bindings', 2, [{'keys': 'Ctrl+A'}])
		)
		self.session.put.assert_called_once_with(
			'https://fman.workflow-tools.com/api/v1/settings/Windows/key_bindings',
			json={'base_revision': 2, 'content': [{'keys': 'Ctrl+A'}]},
			headers={'Authorization': 'Bearer access-token'}, timeout=30
		)

	def test_put_settings_raises_conflict_with_current_document(self):
		self.session.put.return_value = _response(
			{'current': _settings_json()}, status_code=409
		)

		with self.assertRaises(FmanApiConflictError) as caught:
			self.client.put_settings('Windows', 'key_bindings', 2, [])

		self.assertEqual(_settings_document(), caught.exception.current)

	def test_put_settings_raises_conflict_with_null_current_document(self):
		self.session.put.return_value = _response({'current': None}, status_code=409)

		with self.assertRaises(FmanApiConflictError) as caught:
			self.client.put_settings('Windows', 'key_bindings', None, [])

		self.assertIsNone(caught.exception.current)

	def test_get_settings_parses_favorites_layouts_object(self):
		layouts = {'Home': {'panes': ['~', '~/Projects'], 'focus': 1}}
		self.session.get.return_value = _response(
			{**_settings_json(), 'kind': 'favorites_layouts', 'content': layouts}
		)

		document = self.client.get_settings('Windows', 'favorites_layouts')

		self.assertEqual('favorites_layouts', document.kind)
		self.assertEqual(layouts, document.content)

	def test_get_settings_rejects_favorites_layouts_list(self):
		self.session.get.return_value = _response(
			{**_settings_json(), 'kind': 'favorites_layouts', 'content': []}
		)

		with self.assertRaises(FmanApiError):
			self.client.get_settings('Windows', 'favorites_layouts')


class FmanApiDescribeChangesTest(TestCase):
	def setUp(self):
		self.session = Mock()
		self.client = FmanApiClient(
			'access-token', base_url='https://example.invalid', session=self.session
		)
		self.request = DescribeChangesRequest(
			'Prefix each name', '2026-12-26 14:03:11', 'trip', None,
			(DescribedItem('a.jpg', False, None, None),)
		)
		self.url = 'https://example.invalid/api/v1/describe-changes'
		self.headers = {'Authorization': 'Bearer access-token'}

	def test_start_posts_request_and_returns_id(self):
		self.session.post.return_value = _response({'id': 789}, status_code=202)

		self.assertEqual(789, self.client.start_describe_changes(self.request))
		self.session.post.assert_called_once_with(
			self.url, json=self.request.to_json(), headers=self.headers, timeout=30
		)

	def test_start_rejects_invalid_id(self):
		for body in ({}, {'id': True}, {'id': '789'}, {'id': 0}):
			with self.subTest(body=body):
				self.session.post.return_value = _response(body, status_code=202)
				with self.assertRaisesRegex(FmanApiError, 'invalid request ID'):
					self.client.start_describe_changes(self.request)

	def test_refine_posts_only_the_follow_up_message(self):
		self.session.post.return_value = _response({'id': 789}, status_code=202)

		self.assertIsNone(self.client.refine_described_changes(789, 'Use underscores'))
		self.session.post.assert_called_once_with(
			self.url + '/789/messages', json={'message': 'Use underscores'},
			headers=self.headers, timeout=30
		)

	def test_pending_result_returns_none(self):
		self.session.get.return_value = _response({'id': 789}, status_code=202)

		self.assertIsNone(self.client.get_described_changes(789))
		self.session.get.assert_called_once_with(
			self.url + '/789', headers=self.headers, timeout=30
		)

	def test_completed_result_returns_typed_operations(self):
		self.session.get.return_value = _response({
			'id': 789, 'message': None, 'operations': [{
				'type': 'rename', 'from': 'a.jpg', 'to': 'new.jpg',
				'other_pane': False
			}]
		})

		self.assertEqual(DescribedChanges((
			ChangeOperation(ChangeOperationType.RENAME, 'a.jpg', 'new.jpg', False),
		), None), self.client.get_described_changes(789))

	def test_start_uses_first_validation_detail(self):
		self.session.post.return_value = _response({
			'error': True, 'message': 'Invalid input',
			'details': {'items': 'Choose up to 100 files', 'message': 'Too short'}
		}, status_code=422)

		with self.assertRaisesRegex(FmanApiError, '^Choose up to 100 files$'):
			self.client.start_describe_changes(self.request)

	def test_refine_uses_server_message(self):
		self.session.post.return_value = _response({
			'error': True, 'message': 'AI service failed'
		}, status_code=502)

		with self.assertRaisesRegex(FmanApiError, '^AI service failed$'):
			self.client.refine_described_changes(789, 'Use underscores')

	def test_result_keeps_raw_error_for_non_json_body(self):
		response = _response(None, status_code=502)
		response.json.side_effect = ValueError('Not JSON')
		response.text = 'Bad gateway'
		self.session.get.return_value = response

		with self.assertRaisesRegex(FmanApiError, '^fman API returned HTTP 502: Bad'):
			self.client.get_described_changes(789)

	def test_result_uses_server_message_for_missing_request(self):
		self.session.get.return_value = _response(
			{'error': True, 'message': 'Request not found'}, status_code=404
		)

		with self.assertRaisesRegex(FmanApiError, '^Request not found$'):
			self.client.get_described_changes(789)

	def test_result_keeps_auth_error_for_unauthorized_response(self):
		self.session.get.return_value = _response(
			{'error': True, 'message': 'Token expired'}, status_code=401
		)

		with self.assertRaises(FmanApiAuthError):
			self.client.get_described_changes(789)


class FmanApiAuthTest(TestCase):
	def test_auth_init_and_callback_are_typed(self):
		session = Mock()
		session.post.side_effect = [
			_response({'register_code': 'code', 'oauth_url': 'https://login.example'}),
			_response({'access_token': 'token', 'user': {'email': 'user@example.com'}})
		]
		client = FmanApiClient(session=session)
		init = client.start_sign_in('http://127.0.0.1:54321/fman-signin')
		self.assertEqual('code', init.register_code)
		result = client.finish_sign_in('code')
		self.assertEqual('token', result.access_token)
		self.assertEqual('user@example.com', result.email)


def _entry():
	return PluginListEntry(
		'Example', PluginSource.GITHUB, 'https://github.com/example/plugin',
		'v1.0', PluginOs.WINDOWS, '2.1.4'
	)


def _entry_json():
	return _entry().to_json()


def _settings_document():
	return SyncedSettingsDocument.from_json(_settings_json())


def _settings_json():
	return {
		'os': 'Windows', 'kind': 'key_bindings', 'revision': 3,
		'content': [{'keys': 'Ctrl+A'}], 'updated_at': '2026-11-08T20:00:00+00:00'
	}


def _response(data, status_code=200, content=b'', headers=None):
	response = Mock()
	response.status_code = status_code
	response.headers = headers or {}
	response.content = content
	response.json.return_value = data
	response.text = '' if data is None else str(data)
	return response
