"""Typed client for the fman account and plugin catalog API."""
from core.described_changes import (
	DescribeChangesRequest, DescribedChanges, describe_changes_error_message
)
from core.fman_api_models import (
	AccountInfo, AuthCallbackResponse, AuthInitResponse, CatalogPluginInfo,
	CatalogReleaseInfo, FmanApiAuthError, FmanApiConflictError, FmanApiError,
	GitHubPluginInfo, SyncedSettingsDocument
)
from core.plugin_list import PluginListEntry
from core.ui_catalog_fixtures import (
	fixture_archive, fixture_releases, search_fixtures
)
from urllib.parse import quote
from typing import Any

import hashlib
import requests


_API_V1 = '/api/v1'
_GITHUB_PLUGINS_PATH = _API_V1 + '/github-plugins'
_DESCRIBE_CHANGES_PATH = _API_V1 + '/describe-changes'
_TIMEOUT_SECONDS = 30


class FmanApiClient:
	def __init__(self, token: str | None = None, base_url: str | None = None,
			session: Any = None) -> None:
		from fman import links
		self._token = token
		self._base_url = (base_url or links.FMAN_API).rstrip('/')
		self._session = session or requests.Session()

	def start_sign_in(self, redirect_url: str | None = None) -> AuthInitResponse:
		payload = {}
		if redirect_url is not None:
			payload['redirect_url'] = redirect_url
		response = self._request(
			'post', _API_V1 + '/auth/init', json=payload, authenticated=False
		)
		data = self._json_object(response)
		try:
			return AuthInitResponse(data['register_code'], data['oauth_url'])
		except (KeyError, TypeError) as e:
			raise FmanApiError('Invalid auth init response') from e

	def finish_sign_in(self, register_code: str) -> AuthCallbackResponse:
		response = self._request(
			'post', _API_V1 + '/auth/callback',
			json={'register_code': register_code}, authenticated=False
		)
		return self._auth_response(response)

	def refresh(self) -> AuthCallbackResponse:
		response = self._request('post', _API_V1 + '/auth/refresh', json={})
		return self._auth_response(response)

	def me(self) -> AccountInfo:
		response = self._request('get', _API_V1 + '/auth/me')
		user = self._json_object(response).get('user')
		if not isinstance(user, dict):
			raise FmanApiError('Invalid auth me response')
		email = user.get('email')
		name = user.get('name')
		if (email is not None and not isinstance(email, str) or
				name is not None and not isinstance(name, str)):
			raise FmanApiError('Invalid auth me response')
		return AccountInfo(email=email, name=name)

	def get_plugin_list(self) -> tuple[PluginListEntry, ...]:
		response = self._request(
			'get', _API_V1 + '/plugin-list', params={'limit': 200}
		)
		data = self._json_object(response)
		plugins = data.get('plugins')
		if not isinstance(plugins, list):
			raise FmanApiError('Invalid plugin list response: plugins must be a list')
		entries = []
		for plugin in plugins:
			try:
				entries.append(PluginListEntry.from_json(plugin))
			except ValueError:
				# An older build must not lose its whole list over a source it
				# does not know yet.
				continue
		return tuple(entries)

	def put_plugin(self, entry: PluginListEntry) -> PluginListEntry:
		if not isinstance(entry, PluginListEntry):
			raise TypeError('entry must be a PluginListEntry')
		path = _API_V1 + '/plugin-list/' + quote(entry.name, safe='')
		response = self._request('put', path, json=entry.to_json())
		return self._plugin_entry(response)

	def delete_plugin(self, name: str) -> None:
		path = _API_V1 + '/plugin-list/' + quote(name, safe='')
		self._request('delete', path)

	def get_settings(self, os_name: str, kind: str) -> SyncedSettingsDocument | None:
		path = _API_V1 + '/settings/%s/%s' % (
			quote(os_name, safe=''), quote(kind, safe='')
		)
		response = self._request('get', path, allow_not_found=True)
		if response is None:
			return None
		return SyncedSettingsDocument.from_json(self._json_object(response))

	def put_settings(
		self, os_name: str, kind: str, base_revision: int | None, content: list | dict
	) -> SyncedSettingsDocument:
		path = _API_V1 + '/settings/%s/%s' % (
			quote(os_name, safe=''), quote(kind, safe='')
		)
		response = self._request(
			'put', path, json={'base_revision': base_revision, 'content': content},
			settings_conflict=True
		)
		return SyncedSettingsDocument.from_json(self._json_object(response))

	def start_describe_changes(self, request: DescribeChangesRequest) -> int:
		response = self._request(
			'post', _DESCRIBE_CHANGES_PATH, json=request.to_json(),
			use_error_message=True
		)
		request_id = self._json_object(response).get('id')
		if type(request_id) is not int or request_id < 1:
			raise FmanApiError('Invalid Describe changes response: invalid request ID')
		return request_id

	def refine_described_changes(self, request_id: int, message: str) -> None:
		self._request(
			'post', f'{_DESCRIBE_CHANGES_PATH}/{request_id}/messages',
			json={'message': message}, use_error_message=True
		)

	def get_described_changes(self, request_id: int) -> DescribedChanges | None:
		response = self._request(
			'get', f'{_DESCRIBE_CHANGES_PATH}/{request_id}', use_error_message=True
		)
		if response.status_code == 202:
			return None
		return DescribedChanges.from_json(self._json_object(response))

	def search_catalog(
		self, query: str, limit: int = 20
	) -> tuple[CatalogPluginInfo, ...]:
		fixtures = search_fixtures(query, limit)
		if fixtures is not None:
			return fixtures
		response = self._request(
			'get', _API_V1 + '/plugins', authenticated=False,
			params={'q': query, 'limit': limit}
		)
		data = self._json_object(response)
		plugins = data.get('plugins')
		if not isinstance(plugins, list):
			raise FmanApiError('Invalid catalog response: plugins must be a list')
		try:
			return tuple(CatalogPluginInfo(
				name=plugin['name'], description=plugin.get('description') or ''
			) for plugin in plugins)
		except (KeyError, TypeError) as e:
			raise FmanApiError('Invalid catalog plugin response') from e

	def search_github_plugins(self, query: str) -> tuple[GitHubPluginInfo, ...]:
		"""The reviewed GitHub plugins matching every word, in display order."""
		# shortcut: one page of the API's maximum size, until more than 200
		# plugins match an empty search. Typing narrows the list on the server.
		response = self._request(
			'get', _GITHUB_PLUGINS_PATH, authenticated=False,
			params={'q': query, 'limit': 200}
		)
		rows = self._json_object(response).get('github_plugins')
		if not isinstance(rows, list):
			raise FmanApiError('Invalid GitHub plugins response')
		return GitHubPluginInfo.valid_rows(rows)

	def get_github_plugin(self, repo: str) -> GitHubPluginInfo | None:
		"""Read one reviewed plugin by `owner/name`, or None if it is not listed."""
		response = self._request(
			'get', _GITHUB_PLUGINS_PATH + '/' + quote(repo),
			authenticated=False, allow_not_found=True
		)
		if response is None:
			return None
		try:
			return GitHubPluginInfo.from_json(self._json_object(response))
		except ValueError as e:
			raise FmanApiError('Invalid GitHub plugin response: %s' % e) from e

	def get_catalog_releases(self, name: str) -> tuple[CatalogReleaseInfo, ...]:
		fixtures = fixture_releases(name)
		if fixtures is not None:
			return fixtures
		path = _API_V1 + '/plugins/' + quote(name, safe='') + '/releases'
		response = self._request('get', path, authenticated=False)
		data = self._json_object(response)
		releases = data.get('releases')
		if not isinstance(releases, list):
			raise FmanApiError('Invalid catalog releases response')
		try:
			return tuple(CatalogReleaseInfo(release['version']) for release in releases)
		except (KeyError, TypeError) as e:
			raise FmanApiError('Invalid catalog release response') from e

	def catalog_plugin_url(self, name: str) -> str:
		return self._base_url + _API_V1 + '/plugins/' + quote(name, safe='')

	def download_release(self, name: str, version: str) -> bytes:
		fixture = fixture_archive(name, version)
		if fixture is not None:
			return fixture
		path = '%s/plugins/%s/releases/%s/download' % (
			_API_V1, quote(name, safe=''), quote(version, safe='')
		)
		response = self._request('get', path, authenticated=False)
		contents = response.content
		expected_hash = response.headers.get('X-Content-SHA256')
		actual_hash = hashlib.sha256(contents).hexdigest()
		if not expected_hash or actual_hash.lower() != expected_hash.strip().lower():
			raise FmanApiError('Downloaded plugin release failed its SHA-256 check')
		return contents

	def _plugin_entry(self, response: Any) -> PluginListEntry:
		try:
			return PluginListEntry.from_json(self._json_object(response))
		except ValueError as e:
			raise FmanApiError('Invalid plugin list entry: %s' % e) from e

	def _auth_response(self, response: Any) -> AuthCallbackResponse:
		data = self._json_object(response)
		try:
			user = data.get('user') or {}
			return AuthCallbackResponse(
				access_token=data['access_token'], email=user.get('email')
			)
		except (KeyError, AttributeError, TypeError) as e:
			raise FmanApiError('Invalid auth callback response') from e

	def _request(self, method: str, path: str, authenticated: bool = True,
			**kwargs: Any) -> Any:
		allow_not_found = kwargs.pop('allow_not_found', False)
		settings_conflict = kwargs.pop('settings_conflict', False)
		use_error_message = kwargs.pop('use_error_message', False)
		url = self._base_url + path
		headers = dict(kwargs.pop('headers', {}))
		if authenticated:
			if not self._token:
				raise FmanApiAuthError('No fman account token is available')
			headers['Authorization'] = 'Bearer ' + self._token
		try:
			response = getattr(self._session, method)(
				url, headers=headers, timeout=_TIMEOUT_SECONDS, **kwargs
			)
		except requests.RequestException as e:
			# The text of requests errors is a long technical chain, shown to users.
			raise FmanApiError(
				'Could not reach the fman API: ' + e.__class__.__name__
			) from e
		if response.status_code == 401:
			raise FmanApiAuthError('The fman account token was rejected')
		if response.status_code == 404 and allow_not_found:
			return None
		if response.status_code == 409 and settings_conflict:
			data = self._json_object(response)
			if 'current' not in data:
				raise FmanApiError(
					'Invalid settings conflict response: missing current'
				)
			current = data['current']
			if current is not None:
				current = SyncedSettingsDocument.from_json(current)
			raise FmanApiConflictError(current)
		if not 200 <= response.status_code < 300:
			if use_error_message:
				try:
					data = self._json_object(response)
				except FmanApiError:
					pass
				else:
					message = describe_changes_error_message(data)
					if message is not None:
						raise FmanApiError(message)
			raise FmanApiError(
				'fman API returned HTTP %d: %s' % (
					response.status_code, response.text
				)
			)
		return response

	@staticmethod
	def _json_object(response):
		try:
			data = response.json()
		except (ValueError, TypeError) as e:
			raise FmanApiError('fman API returned invalid JSON') from e
		if not isinstance(data, dict):
			raise FmanApiError('fman API response must be a JSON object')
		return data
