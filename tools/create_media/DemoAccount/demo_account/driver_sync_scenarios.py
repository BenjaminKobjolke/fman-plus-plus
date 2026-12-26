"""Prepare meaningful Core sync decisions within the disposable profile."""

from dataclasses import replace
from pathlib import Path

from core.plugin_installation import _get_thirdparty_plugins, record_installation
from core.plugin_list import (
	PluginListEntry, PluginOs, PluginSource, entry_for_installed,
)
from core.plugin_sync import SyncState
from core.settings_sync import (
	SettingsSyncState, SyncedEntry, SyncedSettingsKind, content_hash,
)
from core.settings_sync_runner import _read_local
from fman import PLATFORM

from .driver_sync_names import SETTINGS_PREFIX, SyncScenario
from .driver_sync_store import SyncDocuments
from .sync_fixture import SyncFixture, next_settings_document


_PLUGIN_NAME = 'SyncFixturePlugin'
_PLUGIN_LOCATION = 'https://example.invalid/fman-sync-fixture'
_PLUGIN_VERSION = '1.0.0'
_KEYWORDS = SyncedSettingsKind.COMMAND_KEYWORDS


class SyncScenarios:
	"""Set up local files, fake documents and Core's per-computer sync history."""

	def __init__(self, profile: Path, fixture: SyncFixture) -> None:
		self._profile = profile
		self._fixture = fixture

	def prepare(self, scenario: SyncScenario) -> SyncDocuments:
		if scenario is SyncScenario.SETTINGS_CHANGED:
			return self._fixture.update_documents(_change_keywords)
		fixture_entry = self._install_fixture_plugin()
		if scenario is SyncScenario.PLUGINS_CHANGED:
			return self._prepare_plugin_upload(fixture_entry.name)
		return self._align_with_local_files()

	def _install_fixture_plugin(self) -> PluginListEntry:
		directory = self._profile / 'Plugins' / 'Third-party' / _PLUGIN_NAME
		metadata = directory / 'Plugin.json'
		if metadata.resolve() != metadata:
			raise RuntimeError('Sync fixture plugin metadata leaves its profile.')
		directory.mkdir(parents=True, exist_ok=True)
		# Core discovers installed plugins by directory. This one needs only metadata.
		if not metadata.exists():
			record_installation(
				str(directory), _PLUGIN_LOCATION, _PLUGIN_VERSION,
				PluginSource.CATALOG.value,
			)
		entry = entry_for_installed(directory)
		if entry is None or entry.source is not PluginSource.CATALOG:
			raise ValueError('Sync fixture plugin is missing its catalog metadata.')
		return entry

	def _prepare_plugin_upload(self, name: str) -> SyncDocuments:
		def remove_remote_plugin(documents: SyncDocuments) -> SyncDocuments:
			documents.plugins.pop(name, None)
			return documents

		state = SyncState.load()
		state.synced_names.discard(name)
		state.ignored.pop(name, None)
		documents = self._fixture.update_documents(remove_remote_plugin)
		state.save()
		return documents

	def _align_with_local_files(self) -> SyncDocuments:
		installed = {
			Path(directory).name: entry_for_installed(directory)
			for directory in _get_thirdparty_plugins()
		}
		local = {kind: _read_local(kind) for kind in SyncedSettingsKind}

		def align(documents: SyncDocuments) -> SyncDocuments:
			for kind, content in local.items():
				path = _settings_path(kind)
				previous = documents.settings.get(path)
				if (
					previous is None
					or content_hash(previous['content']) != content_hash(content)
				):
					documents.settings[path] = next_settings_document(
						path, content, previous,
					)
			return replace(documents, plugins={
				name: entry.to_json()
				for name, entry in installed.items()
				if entry is not None
			})

		documents = self._fixture.update_documents(align)
		SettingsSyncState({
			kind: SyncedEntry(
				int(documents.settings[_settings_path(kind)]['revision']),
				content_hash(content),
			)
			for kind, content in local.items()
		}).save()
		SyncState(synced_names=set(installed)).save()
		return documents


def _settings_path(kind: SyncedSettingsKind) -> str:
	return f'{SETTINGS_PREFIX}{PluginOs(PLATFORM).value}/{kind.value}'


def _change_keywords(documents: SyncDocuments) -> SyncDocuments:
	path = _settings_path(_KEYWORDS)
	previous = documents.settings.get(path)
	document = next_settings_document(path, {}, previous)
	counter = int(document['revision'])
	local = _read_local(_KEYWORDS)
	previous_content = previous['content'] if previous is not None else None
	content = {'copy': [f'fixture sync {counter}']}
	while content == local or content == previous_content:
		counter += 1
		content = {'copy': [f'fixture sync {counter}']}
	document['content'] = content
	documents.settings[path] = document
	return documents
