"""Validated, session-scoped catalog data for the UI driver's local fixtures."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import json
import os
import sys


MODE_ENV = 'FMAN_UI_PLUGIN_UPDATE_FIXTURES'
MANIFEST_ENV = 'FMAN_UI_PLUGIN_UPDATE_MANIFEST'
FIXTURE_DIRECTORY = Path('Local') / 'PluginUpdateFixtures'
MANIFEST_NAME = 'manifest.json'
_SUPPORTED = {
	'FmanOutdatedPluginFixture': ('v1.0.0', {'v2.0.0', 'v3.0.0'}),
	'FmanCurrentPluginFixture': ('v2.0.0', {'v2.0.0'}),
}


class PluginUpdateFixtureError(ValueError):
	"""The active UI fixture manifest is malformed or escapes its session."""


@dataclass(frozen=True)
class PluginUpdateFixtureRelease:
	version: str
	archive: Path


@dataclass(frozen=True)
class PluginUpdateFixture:
	name: str
	location: str
	installed_version: str
	latest_version: str
	short_description: str
	long_description: str
	releases: tuple[PluginUpdateFixtureRelease, ...]


@dataclass(frozen=True)
class PluginUpdateFixtureCatalog:
	plugins: tuple[PluginUpdateFixture, ...]

	def search(self, query: str, limit: int) -> tuple[PluginUpdateFixture, ...]:
		matches = tuple(plugin for plugin in self.plugins
			if query.casefold() in plugin.name.casefold())
		return matches[:limit]

	def plugin(self, name: str) -> PluginUpdateFixture:
		for plugin in self.plugins:
			if plugin.name == name:
				return plugin
		raise PluginUpdateFixtureError(
			'Unknown plugin update fixture: %s' % name)

	def release(self, name: str, version: str) -> PluginUpdateFixtureRelease:
		plugin = self.plugin(name)
		for release in plugin.releases:
			if release.version == version:
				return release
		raise PluginUpdateFixtureError(
			'Unknown release %s for plugin update fixture %s' % (version, name))


def active_catalog() -> PluginUpdateFixtureCatalog | None:
	"""Read and validate the manifest when this isolated automation session opts in."""
	if (os.environ.get(MODE_ENV) != '1' or getattr(sys, 'frozen', False)):
		return None
	profile_value = os.environ.get('FMAN_DATA_DIRECTORY')
	manifest_value = os.environ.get(MANIFEST_ENV)
	if not profile_value or not manifest_value:
		raise PluginUpdateFixtureError(
			'Plugin update fixture mode requires its isolated profile and manifest')
	profile = Path(profile_value).resolve()
	manifest = Path(manifest_value).resolve()
	fixture_root = (profile / FIXTURE_DIRECTORY).resolve()
	expected_manifest = fixture_root / MANIFEST_NAME
	if manifest != expected_manifest:
		raise PluginUpdateFixtureError(
			'Plugin update fixture manifest does not match the active profile')
	if not _automation_enabled(profile):
		return None
	try:
		data = json.loads(manifest.read_text(encoding='utf-8'))
		return _parse_catalog(data, fixture_root)
	except PluginUpdateFixtureError:
		raise
	except (OSError, UnicodeError, ValueError, TypeError) as error:
		raise PluginUpdateFixtureError(
			'Invalid plugin update fixture manifest: %s' % error) from error


def long_description(name: str) -> str | None:
	"""Return an active fixture's information text, or None for other plugins."""
	catalog = active_catalog()
	if catalog is None:
		return None
	return next((plugin.long_description for plugin in catalog.plugins
		if plugin.name == name), None)


def _automation_enabled(profile: Path) -> bool:
	settings_path = profile / 'Local' / 'Settings.json'
	try:
		settings = json.loads(settings_path.read_text(encoding='utf-8'))
	except (OSError, UnicodeError, ValueError):
		return False
	scripting = settings.get('scripting_api') if isinstance(settings, dict) else None
	return (isinstance(scripting, dict) and scripting.get('enabled') is True
		and scripting.get('automation') is True)


def _parse_catalog(data: Any, fixture_root: Path) -> PluginUpdateFixtureCatalog:
	if not isinstance(data, dict) or not isinstance(data.get('plugins'), list):
		raise PluginUpdateFixtureError(
			'Invalid plugin update fixture manifest: plugins must be a list')
	plugins = []
	seen = set()
	for item in data['plugins']:
		plugin = _parse_plugin(item, fixture_root)
		if plugin.name in seen:
			raise PluginUpdateFixtureError(
				'Duplicate plugin update fixture: %s' % plugin.name)
		seen.add(plugin.name)
		plugins.append(plugin)
	if seen != set(_SUPPORTED):
		raise PluginUpdateFixtureError(
			'Invalid plugin update fixture manifest: expected the supported fixtures')
	return PluginUpdateFixtureCatalog(tuple(plugins))


def _parse_plugin(item: Any, fixture_root: Path) -> PluginUpdateFixture:
	if not isinstance(item, dict):
		raise PluginUpdateFixtureError('Invalid plugin update fixture entry')
	name = item.get('name')
	if name not in _SUPPORTED:
		raise PluginUpdateFixtureError(
			'Unsupported plugin update fixture name: %s' % name)
	installed_version, supported_versions = _SUPPORTED[name]
	latest = item.get('latest_version')
	if (item.get('installed_version') != installed_version or
			latest not in supported_versions):
		raise PluginUpdateFixtureError(
			'Unsupported version for plugin update fixture %s' % name)
	location = 'https://github.com/fman-plugins/' + name
	if item.get('location') != location:
		raise PluginUpdateFixtureError(
			'Invalid catalog location for plugin update fixture %s' % name)
	short = item.get('short_description')
	long = item.get('long_description')
	if not isinstance(short, str) or not isinstance(long, str):
		raise PluginUpdateFixtureError(
			'Invalid descriptions for plugin update fixture %s' % name)
	releases = _parse_releases(
		name, item.get('releases'), supported_versions, fixture_root)
	return PluginUpdateFixture(
		name, location, installed_version, latest, short, long, releases)


def _parse_releases(
	name: str, releases_data: Any, supported_versions: set[str],
	fixture_root: Path
) -> tuple[PluginUpdateFixtureRelease, ...]:
	if not isinstance(releases_data, list):
		raise PluginUpdateFixtureError(
			'Invalid releases for plugin update fixture %s' % name)
	releases = []
	versions = set()
	for release in releases_data:
		if not isinstance(release, dict):
			raise PluginUpdateFixtureError('Invalid plugin update fixture release')
		version = release.get('version')
		relative_archive = release.get('archive')
		if version not in supported_versions or version in versions:
			raise PluginUpdateFixtureError(
				'Unsupported release for plugin update fixture %s' % name)
		if not isinstance(relative_archive, str):
			raise PluginUpdateFixtureError('Invalid plugin update fixture archive path')
		archive = (fixture_root / relative_archive).resolve()
		if (not archive.is_relative_to(fixture_root) or
				archive == fixture_root or not archive.is_file()):
			raise PluginUpdateFixtureError(
				'Plugin update fixture archive is missing or outside its profile')
		if _has_symlink(fixture_root, archive):
			raise PluginUpdateFixtureError(
				'Plugin update fixture archive cannot use linked paths')
		releases.append(PluginUpdateFixtureRelease(version, archive))
		versions.add(version)
	if versions != supported_versions:
		raise PluginUpdateFixtureError(
			'Plugin update fixture is missing a supported archive: %s' % name)
	return tuple(releases)


def _has_symlink(root: Path, path: Path) -> bool:
	current = root
	for part in path.relative_to(root).parts:
		current = current / part
		if current.is_symlink():
			return True
	return False
