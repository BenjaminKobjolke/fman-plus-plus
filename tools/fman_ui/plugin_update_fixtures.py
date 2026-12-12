"""Create local plugin update fixtures inside an isolated driver profile."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from typing import TypeAlias
import zipfile


FIXTURE_DIRECTORY = Path('Local') / 'PluginUpdateFixtures'
MANIFEST_NAME = 'manifest.json'
CATALOG_LOCATION = 'https://github.com/fman-plugins/{name}'


@dataclass(frozen=True)
class PluginReleaseFixture:
	version: str


@dataclass(frozen=True)
class PluginUpdateFixture:
	name: str
	installed_version: str
	latest_version: str
	short_description: str
	long_description: str
	releases: tuple[PluginReleaseFixture, ...]


@dataclass(frozen=True)
class FmanOutdatedPluginFixture(PluginUpdateFixture):
	pass


@dataclass(frozen=True)
class FmanCurrentPluginFixture(PluginUpdateFixture):
	pass


OUTDATED_PLUGIN_FIXTURE = FmanOutdatedPluginFixture(
	name='FmanOutdatedPluginFixture',
	installed_version='v1.0.0',
	latest_version='v2.0.0',
	short_description='A disposable plugin with a pending update.',
	long_description='A harmless local fixture for checking plugin updates.',
	releases=(
		PluginReleaseFixture('v2.0.0'),
		PluginReleaseFixture('v3.0.0'),
	),
)
CURRENT_PLUGIN_FIXTURE = FmanCurrentPluginFixture(
	name='FmanCurrentPluginFixture',
	installed_version='v2.0.0',
	latest_version='v2.0.0',
	short_description='A disposable current plugin.',
	long_description='A harmless local fixture that stays current.',
	releases=(PluginReleaseFixture('v2.0.0'),),
)
PLUGIN_FIXTURES: tuple[PluginUpdateFixture, ...] = (
	OUTDATED_PLUGIN_FIXTURE, CURRENT_PLUGIN_FIXTURE)

PluginFixtureManifest: TypeAlias = Path


def _plugin_metadata(fixture: PluginUpdateFixture, version: str) -> dict[str, str]:
	return {
		'source': 'catalog',
		'location': CATALOG_LOCATION.format(name=fixture.name),
		'ref': version,
	}


def _write_plugin_package(destination: Path, fixture: PluginUpdateFixture,
		version: str) -> None:
	destination.mkdir(parents=True, exist_ok=True)
	(destination / 'Plugin.json').write_text(
		json.dumps(_plugin_metadata(fixture, version), indent=2), encoding='utf-8')
	(destination / '__init__.py').write_text(
		'"""Harmless local plugin update fixture."""\n', encoding='utf-8')
	(destination / 'fixture.py').write_text(
		"VERSION = %r\n" % version, encoding='utf-8')


def _write_release_archive(directory: Path, fixture: PluginUpdateFixture,
			release: PluginReleaseFixture) -> str:
	archive_name = '%s-%s.zip' % (fixture.name, release.version)
	archive_path = directory / 'releases' / archive_name
	archive_path.parent.mkdir(parents=True, exist_ok=True)
	package_path = directory / '_archive' / fixture.name
	_write_plugin_package(package_path, fixture, release.version)
	try:
		with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as archive:
			for path in sorted(package_path.iterdir()):
				archive.write(path, '%s/%s' % (fixture.name, path.name))
	finally:
		for path in package_path.iterdir():
			path.unlink()
		package_path.rmdir()
		package_path.parent.rmdir()
	return str(Path('releases') / archive_name)


def _manifest_entry(directory: Path,
		fixture: PluginUpdateFixture) -> dict[str, object]:
	releases = []
	for release in fixture.releases:
		releases.append({
			'version': release.version,
			'archive': _write_release_archive(directory, fixture, release),
		})
	return {
		'name': fixture.name,
		'location': CATALOG_LOCATION.format(name=fixture.name),
		'installed_version': fixture.installed_version,
		'latest_version': fixture.latest_version,
		'short_description': fixture.short_description,
		'long_description': fixture.long_description,
		'releases': releases,
	}


def seed_plugin_update_fixtures(profile: Path) -> PluginFixtureManifest:
	"""Install the fixed plugin set and return its local catalog manifest path."""
	profile = Path(profile).resolve()
	directory = profile / FIXTURE_DIRECTORY
	directory.mkdir(parents=True, exist_ok=True)
	installed_plugins = profile / 'Plugins' / 'Third-party'
	installed_plugins.mkdir(parents=True, exist_ok=True)
	entries = []
	for fixture in PLUGIN_FIXTURES:
		_write_plugin_package(
			installed_plugins / fixture.name, fixture, fixture.installed_version)
		entries.append(_manifest_entry(directory, fixture))
	manifest = directory / MANIFEST_NAME
	manifest.write_text(json.dumps({'plugins': entries}, indent=2),
		encoding='utf-8')
	return manifest


def fixture_expectations() -> tuple[dict[str, str], ...]:
	"""Return the installed and initially advertised versions for launch JSON."""
	return tuple({
		'name': fixture.name,
		'installed_version': fixture.installed_version,
		'latest_version': fixture.latest_version,
	} for fixture in PLUGIN_FIXTURES)


def _owned_manifest(profile: Path, manifest: Path) -> Path:
	requested_profile = Path(profile).absolute()
	manifest = Path(manifest).absolute()
	if requested_profile.is_symlink() or manifest.is_symlink():
		raise ValueError('Plugin update fixture paths must not be linked.')
	profile = requested_profile.resolve(strict=True)
	fixture_directory = profile / FIXTURE_DIRECTORY
	expected = fixture_directory / MANIFEST_NAME
	if manifest != expected:
		raise ValueError('Plugin update fixture manifest is outside its session.')
	for path in (fixture_directory, expected):
		try:
			if path.is_symlink():
				raise ValueError('Plugin update fixture paths must not be linked.')
		except OSError as error:
			raise ValueError('Plugin update fixture paths are unavailable.') from error
	try:
		resolved_directory = fixture_directory.resolve(strict=True)
		resolved_manifest = manifest.resolve(strict=True)
		resolved_expected = expected.resolve(strict=True)
	except OSError as error:
		raise ValueError('Plugin update fixture manifest is missing.') from error
	if resolved_directory != fixture_directory or \
			resolved_manifest != resolved_expected or not resolved_manifest.is_file():
		raise ValueError('Plugin update fixture manifest is outside its session.')
	return resolved_manifest


def advance_plugin_update_release(profile: Path, manifest: Path,
		version: str) -> dict[str, str]:
	"""Atomically advertise a fixed release in one owned session profile."""
	if version not in ('v2.0.0', 'v3.0.0'):
		raise ValueError('Unsupported plugin update fixture release.')
	resolved_manifest = _owned_manifest(profile, manifest)
	try:
		data = json.loads(resolved_manifest.read_text(encoding='utf-8'))
		plugins = data['plugins']
		entry = next(plugin for plugin in plugins
			if plugin['name'] == OUTDATED_PLUGIN_FIXTURE.name)
		entry['latest_version'] = version
	except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
		raise ValueError('Plugin update fixture manifest is invalid.') from error
	temporary_path = None
	try:
		with tempfile.NamedTemporaryFile(
			mode='w', encoding='utf-8', dir=resolved_manifest.parent,
			prefix='.manifest-', suffix='.tmp', delete=False) as temporary:
			json.dump(data, temporary, indent=2)
			temporary_path = Path(temporary.name)
		os.replace(temporary_path, resolved_manifest)
		temporary_path = None
	finally:
		if temporary_path is not None:
			temporary_path.unlink(missing_ok=True)
	return {
		'name': OUTDATED_PLUGIN_FIXTURE.name,
		'installed_version': OUTDATED_PLUGIN_FIXTURE.installed_version,
		'latest_version': version,
	}
