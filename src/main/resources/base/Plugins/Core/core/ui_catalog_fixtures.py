"""Answers catalog API calls from the UI driver's local fixtures.

Every function returns None when its fixture mode is off, so the API client
falls through to the real catalog.
"""
from core.fman_api_models import (
	CatalogPluginInfo, CatalogReleaseInfo, FmanApiError
)
from core.ui_plugin_update_fixtures import (
	PluginUpdateFixtureCatalog, PluginUpdateFixtureError, active_catalog
)

import json
import os


def search_fixtures(
	query: str, limit: int
) -> tuple[CatalogPluginInfo, ...] | None:
	updates = _update_catalog()
	descriptions = _description_entries()
	if updates is None and descriptions is None:
		return None
	matches = tuple(entry for entry in descriptions or ()
		if query.casefold() in entry.name.casefold())
	if updates is None:
		return matches[:limit]
	merged = {
		plugin.name: CatalogPluginInfo(plugin.name, plugin.short_description)
		for plugin in updates.search(query, limit)
	}
	merged.update((entry.name, entry) for entry in matches)
	return tuple(merged.values())[:limit]


def fixture_releases(name: str) -> tuple[CatalogReleaseInfo, ...] | None:
	updates = _update_catalog()
	if updates is None:
		return None
	try:
		plugin = updates.plugin(name)
	except PluginUpdateFixtureError as error:
		raise FmanApiError(str(error)) from error
	releases = sorted(plugin.releases, key=lambda release: (
		release.version != plugin.latest_version, release.version))
	return tuple(CatalogReleaseInfo(release.version) for release in releases)


def fixture_archive(name: str, version: str) -> bytes | None:
	updates = _update_catalog()
	if updates is None:
		return None
	try:
		return updates.release(name, version).archive.read_bytes()
	except (PluginUpdateFixtureError, OSError) as error:
		raise FmanApiError(str(error)) from error


def _update_catalog() -> PluginUpdateFixtureCatalog | None:
	try:
		return active_catalog()
	except PluginUpdateFixtureError as error:
		raise FmanApiError(str(error)) from error


def _description_entries() -> tuple[CatalogPluginInfo, ...] | None:
	catalog = os.environ.get('FMAN_UI_PLUGIN_INFO_CATALOG')
	if os.environ.get('FMAN_UI_PLUGIN_INFO_FIXTURES') != '1' or catalog is None:
		return None
	try:
		plugins = json.loads(catalog)
		if not isinstance(plugins, list):
			raise ValueError()
	except ValueError as error:
		raise FmanApiError('Invalid plugin info fixture catalog') from error
	return tuple(
		CatalogPluginInfo(plugin['name'], plugin['description'])
		for plugin in plugins if isinstance(plugin, dict)
		and isinstance(plugin.get('name'), str)
		and isinstance(plugin.get('description'), str)
	)
