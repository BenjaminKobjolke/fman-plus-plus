"""Look up and safely apply updates for installed third-party plugins."""
from core.fman_api import FmanApiClient, FmanApiError
from core.forgejo import ForgejoRepo
from core.github import GitHubRepo
from core.gitlab import GitLabProject
from core.listed_plugins import fetch_repo
from core.plugin_catalog import CatalogPlugin
from core.plugin_hosts import repo_for_location
from core.plugin_installation import (
	install_zip, load_installed_plugin, remove_plugin_dir, record_installation
)
from core.plugin_list import (
	PluginListEntry, PluginSource, entry_for_installed
)
from core.plugin_sync import record_install
from core.release_notes import parse_label
from concurrent.futures import ThreadPoolExecutor
from core.settings import SETTINGS_FILE, get_setting
from dataclasses import dataclass
from enum import Enum
from fman import show_alert, YES, NO
from typing import Iterable
from urllib.error import URLError

import json
import os
import re


INSTALL_FROM_SOURCE_SETTING = 'plugin_install_from_source'
CHECK_ON_STARTUP_SETTING = 'check_plugin_updates_on_startup'
PluginRepo = GitHubRepo | GitLabProject | ForgejoRepo | CatalogPlugin


def is_enabled(key: str) -> bool:
	"""Read an opt-in Core setting; only literal True enables it."""
	return get_setting(SETTINGS_FILE, key, False) is True


def latest_ref(repo: PluginRepo) -> str:
	"""Return the latest release, or optionally the newest source commit."""
	try:
		return repo.get_latest_release()
	except LookupError:
		if not is_enabled(INSTALL_FROM_SOURCE_SETTING) or isinstance(
				repo, CatalogPlugin):
			raise
		return repo.get_latest_commit()


def display_ref(ref: str) -> str:
	"""Shorten a full Git SHA for display while preserving release tags."""
	if re.fullmatch(r'[0-9a-fA-F]{40}', ref):
		return ref[:8]
	return ref


def installed_ref(plugin_dir: str) -> str:
	"""Read the recorded ref or legacy version from a plugin's metadata."""
	try:
		with open(os.path.join(plugin_dir, 'Plugin.json'), encoding='utf-8') as file:
			metadata = json.load(file)
		if not isinstance(metadata, dict):
			return ''
		ref = metadata.get('ref') or metadata.get('version')
		return ref if isinstance(ref, str) else ''
	except (OSError, UnicodeError, ValueError, TypeError):
		return ''


def repo_for_installed(entry: PluginListEntry) -> PluginRepo:
	"""Build the provider adapter described by an installed plugin entry."""
	if entry.source == PluginSource.CATALOG:
		return CatalogPlugin(FmanApiClient(), entry.name)
	if entry.source in (PluginSource.GITLAB, PluginSource.FORGEJO):
		return repo_for_location(entry.source, entry.location)
	if entry.source == PluginSource.GITHUB:
		prefix = 'https://github.com/'
		if not entry.location.startswith(prefix):
			raise ValueError('GitHub plugin location must be an https GitHub URL')
		parts = entry.location[len(prefix):].split('/')
		if len(parts) != 2 or not all(parts):
			raise ValueError('GitHub plugin location must contain owner and repo')
		return fetch_repo('/'.join(parts))
	raise ValueError('Unsupported plugin source: %s' % entry.source)


class VersionState(Enum):
	UPDATE_AVAILABLE = 'update_available'
	UP_TO_DATE = 'up_to_date'
	NO_RELEASE = 'no_release'
	CHECK_FAILED = 'check_failed'
	UNKNOWN_SOURCE = 'unknown_source'


@dataclass(frozen=True)
class PluginVersionStatus:
	name: str
	plugin_dir: str
	installed: str
	latest: str
	state: VersionState
	repo: PluginRepo | None

	def hint(self) -> str:
		installed = display_ref(self.installed) if self.installed else 'unknown'
		if self.state == VersionState.NO_RELEASE:
			latest = 'none (no release)'
		elif self.state in (VersionState.CHECK_FAILED, VersionState.UNKNOWN_SOURCE):
			latest = 'unknown'
		else:
			latest = display_ref(self.latest) if self.latest else 'unknown'
		result = 'installed %s · latest %s' % (installed, latest)
		if self.state == VersionState.UPDATE_AVAILABLE:
			result += ' · update available'
		return result


def check_installed(plugin_dirs: Iterable[str]) -> tuple[PluginVersionStatus, ...]:
	"""Check every installed third-party plugin independently, in parallel.

	Each check makes network requests; run serially they delay the plugin list.
	"""
	with ThreadPoolExecutor(max_workers=8) as executor:
		return tuple(executor.map(_check_one, plugin_dirs))


def _check_one(plugin_dir: str) -> PluginVersionStatus:
	name = os.path.basename(os.path.normpath(plugin_dir))
	installed = installed_ref(plugin_dir)
	try:
		entry = entry_for_installed(plugin_dir)
	except (OSError, TypeError, ValueError):
		entry = None
	if entry is None:
		return PluginVersionStatus(
			name, plugin_dir, installed, '', VersionState.UNKNOWN_SOURCE, None
		)
	repo = None
	try:
		repo = repo_for_installed(entry)
		latest = latest_ref(repo)
	except LookupError:
		return PluginVersionStatus(
			name, plugin_dir, installed or entry.version, '',
			VersionState.NO_RELEASE, repo
		)
	except (URLError, ValueError, KeyError, FmanApiError):
		return PluginVersionStatus(
			name, plugin_dir, installed or entry.version, '',
			VersionState.CHECK_FAILED, repo
		)
	up_to_date = latest == entry.version or _is_newer(entry.version, latest)
	return PluginVersionStatus(
		name, plugin_dir, installed or entry.version, latest,
		VersionState.UP_TO_DATE if up_to_date
		else VersionState.UPDATE_AVAILABLE, repo
	)


def _is_newer(installed: str, latest: str) -> bool:
	"""Whether a release was installed that still waits for its review."""
	installed_version, latest_version = (
		parse_label(ref.removeprefix('v')) for ref in (installed, latest)
	)
	return installed_version is not None and latest_version is not None and \
		installed_version > latest_version


def apply_update(status: PluginVersionStatus, window: object) -> bool:
	"""Download first, then replace, record, and load the updated plugin."""
	repo = status.repo
	if repo is None:
		return False
	archive = repo.download_zipball(status.latest)
	remove_plugin_dir(status.plugin_dir)
	plugin_dir = install_zip(status.name, archive)
	if isinstance(repo, GitHubRepo):
		record_installation(plugin_dir, repo.url, status.latest)
	else:
		record_installation(
			plugin_dir, repo.location, status.latest, source=repo.source
		)
	loaded = load_installed_plugin(plugin_dir, window)
	if loaded:
		entry = entry_for_installed(plugin_dir)
		if entry is not None:
			record_install(entry)
	return loaded


def offer_update(status: PluginVersionStatus, window: object) -> None:
	"""Ask before installing an update, or explain the current installed ref."""
	installed = display_ref(status.installed) if status.installed else 'unknown'
	latest = status.hint().split(' · latest ', 1)[1]
	if status.state == VersionState.UPDATE_AVAILABLE:
		answer = show_alert(
			'Update %s?\n\nInstalled: %s\nLatest on server: %s' % (
				status.name, installed, display_ref(status.latest)
			), YES | NO, NO
		)
		if answer & YES:
			from core.commands.plugins import StatusMessage
			with StatusMessage('Updating %s...' % status.name):
				updated = apply_update(status, window)
			if updated:
				show_alert('Plugin %r was successfully updated.' % status.name)
		return
	show_alert(
		'%s is already installed.\n\nInstalled: %s\nLatest on server: %s' % (
			status.name, installed, latest
		)
	)
