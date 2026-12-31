"""Errors and value objects of the fman account and plugin catalog API."""
from core.plugin_list import PluginOs
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import re


_GITHUB_REPO_RE = re.compile(r'[A-Za-z0-9-]+/[A-Za-z0-9][A-Za-z0-9._-]*')
_COMMIT_RE = re.compile(r'[0-9a-f]{40}')


class FmanApiError(Exception):
	"""An unsuccessful or malformed fman API response."""


class FmanApiAuthError(FmanApiError):
	"""The stored account token was rejected by the API."""


class FmanApiConflictError(FmanApiError):
	"""A settings save was based on an outdated revision."""

	def __init__(self, current: 'SyncedSettingsDocument | None') -> None:
		super().__init__('The synced settings have changed on another installation')
		self.current = current


@dataclass(frozen=True)
class AuthInitResponse:
	register_code: str
	oauth_url: str


@dataclass(frozen=True)
class AuthCallbackResponse:
	access_token: str
	email: str | None = None


@dataclass(frozen=True)
class AccountInfo:
	email: str | None
	name: str | None


@dataclass(frozen=True)
class CatalogPluginInfo:
	name: str
	description: str


@dataclass(frozen=True)
class GitHubPluginInfo:
	"""A reviewed GitHub plugin and the commit that was approved."""

	repo: str
	description: str
	stars: int
	ref: str
	commit_sha: str
	long_description: str | None = None

	@classmethod
	def from_json(cls, data: Any) -> 'GitHubPluginInfo':
		if not isinstance(data, dict):
			raise ValueError('GitHub plugin must be a JSON object')
		repo, commit_sha = data.get('repo'), data.get('commit_sha')
		# The name becomes a folder name, and both become part of a URL.
		if not isinstance(repo, str) or not _GITHUB_REPO_RE.fullmatch(repo):
			raise ValueError('Invalid GitHub plugin repo: %r' % (repo,))
		if not isinstance(commit_sha, str) or not _COMMIT_RE.fullmatch(commit_sha):
			raise ValueError('Invalid GitHub plugin commit: %r' % (commit_sha,))
		stars, ref = data.get('stars'), data.get('ref')
		if type(stars) is not int or not isinstance(ref, str) or not ref:
			raise ValueError('Invalid GitHub plugin stars or ref')
		description = data.get('description') or ''
		long_description = data.get('long_description')
		if not isinstance(description, str) or \
				not isinstance(long_description, str | None):
			raise ValueError('Invalid GitHub plugin description')
		return cls(repo, description, stars, ref, commit_sha, long_description)

	@classmethod
	def valid_rows(cls, rows: list) -> 'tuple[GitHubPluginInfo, ...]':
		"""Skip invalid rows, so one bad entry does not hide all other plugins."""
		plugins = []
		for row in rows:
			try:
				plugins.append(cls.from_json(row))
			except ValueError:
				continue
		return tuple(plugins)


@dataclass(frozen=True)
class CatalogReleaseInfo:
	version: str


@dataclass(frozen=True)
class SyncedSettingsDocument:
	os: str
	kind: str
	revision: int
	content: list | dict
	updated_at: str

	@classmethod
	def from_json(cls, data: Any) -> 'SyncedSettingsDocument':
		if not isinstance(data, dict):
			raise FmanApiError('Invalid synced settings response: expected an object')
		try:
			os_name = data['os']
			kind = data['kind']
			revision = data['revision']
			content = data['content']
			updated_at = data['updated_at']
		except (KeyError, TypeError) as e:
			raise FmanApiError(
				'Invalid synced settings response: missing fields'
			) from e
		valid_os = {item.value for item in PluginOs}
		valid_kinds = {
			'key_bindings', 'viewer_key_bindings', 'command_titles',
			'command_keywords', 'favorites_layouts'
		}
		if (
			not isinstance(os_name, str) or os_name not in valid_os
			or not isinstance(kind, str) or kind not in valid_kinds
		):
			raise FmanApiError('Invalid synced settings response: unknown os or kind')
		if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
			raise FmanApiError('Invalid synced settings response: invalid revision')
		if kind in ('key_bindings', 'viewer_key_bindings'):
			valid_content = isinstance(content, list)
		else:
			valid_content = isinstance(content, dict)
		if not valid_content:
			raise FmanApiError('Invalid synced settings response: invalid content')
		if not isinstance(updated_at, str):
			raise FmanApiError('Invalid synced settings response: invalid updated_at')
		try:
			datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
		except ValueError as e:
			raise FmanApiError(
				'Invalid synced settings response: invalid updated_at'
			) from e
		return cls(os_name, kind, revision, content, updated_at)
