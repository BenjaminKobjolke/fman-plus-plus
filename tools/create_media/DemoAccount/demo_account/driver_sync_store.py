"""Persist the fake account's remote documents in its disposable profile."""

import json
from dataclasses import asdict, dataclass, field
from os import getpid
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep
from uuid import uuid4

from .driver_sync_names import (
	SETTINGS_PREFIX, SYNC_CONTROL_FILE, SYNC_DIRECTORY, SYNC_DOCUMENTS_FILE,
	SYNC_STATE_FILE, SyncControl, SyncRuntimeState, read_json_object, sync_file_path,
)


_STATE_REPLACE_ATTEMPTS = 20
_REPLACE_RETRY_INTERVAL_S = .01


@dataclass(frozen=True)
class SyncDocuments:
	"""Keep both document collections together for each atomic replacement."""

	settings: dict[str, dict[str, object]] = field(default_factory=dict)
	plugins: dict[str, dict[str, object]] = field(default_factory=dict)


class SyncDocumentStore:
	"""Read and replace one session's documents under the fixture's lock."""

	def __init__(self, profile: Path, session_id: str) -> None:
		self._profile = profile.resolve()
		self._session_id = session_id

	def load(self) -> SyncDocuments:
		return self._load(self._document_path())

	def save(self, documents: SyncDocuments) -> None:
		path = self._document_path()
		# Refuse to overwrite a file that became damaged or foreign after launch.
		self._load(path)
		_validate_documents(documents.settings, documents.plugins)
		_write_json_atomic(path, {
			'session_id': self._session_id,
			'settings': documents.settings,
			'plugins': documents.plugins,
		})

	def _load(self, path: Path) -> SyncDocuments:
		data = read_json_object(path, 'document file')
		if data is None:
			return SyncDocuments()
		if data.get('session_id') != self._session_id:
			raise ValueError('Sync fixture documents belong to a different session')
		settings, plugins = data.get('settings'), data.get('plugins')
		_validate_documents(settings, plugins)
		return SyncDocuments(settings, plugins)

	def _document_path(self) -> Path:
		path = (self._profile / SYNC_DIRECTORY / SYNC_DOCUMENTS_FILE).resolve()
		if not path.is_relative_to(self._profile):
			raise ValueError('Sync fixture document path leaves its profile')
		return path


class SyncStateStore:
	"""Write one atomic state snapshot per observation under the observer lock."""

	def __init__(self, profile: Path, session_id: str) -> None:
		self._profile = profile
		self._session_id = session_id

	def validate_previous(self) -> None:
		old = read_json_object(self._path(), 'state')
		if old is None:
			return
		if old.get('session_id') != self._session_id:
			raise ValueError('Sync fixture state belongs to a different session')
		SyncRuntimeState.from_json(old)

	def new_state(self, documents: SyncDocuments) -> SyncRuntimeState:
		return SyncRuntimeState(
			self._session_id, uuid4().hex, getpid(),
			document_revisions=document_revisions(documents),
		)

	def read_control(self, start_id: str) -> SyncControl:
		path = sync_file_path(self._profile, SYNC_CONTROL_FILE)
		return SyncControl.read(path, start_id)

	def save(self, state: SyncRuntimeState) -> None:
		_write_json_atomic(
			self._path(), asdict(state), replace_attempts=_STATE_REPLACE_ATTEMPTS,
		)

	def _path(self) -> Path:
		return sync_file_path(self._profile, SYNC_STATE_FILE)


def document_revisions(documents: SyncDocuments) -> dict[str, int]:
	revisions = {}
	for document in documents.settings.values():
		key = settings_revision_key(document)
		if key is not None:
			revisions[key] = int(document['revision'])
	return revisions


def settings_revision_key(document: dict[str, object]) -> str | None:
	"""Expose only known platform and document kinds from settings requests."""
	# The document store also serves the standalone, Core-free router tests.
	from core.plugin_list import PluginOs
	from core.settings_sync import SyncedSettingsKind

	os_name, kind = document.get('os'), document.get('kind')
	try:
		return f'{PluginOs(os_name).value}/{SyncedSettingsKind(kind).value}'
	except ValueError:
		return None


def _validate_documents(settings: object, plugins: object) -> None:
	if not isinstance(settings, dict) or not all(
		_valid_settings(path, document) for path, document in settings.items()
	):
		raise ValueError('Invalid settings documents in sync fixture')
	if not isinstance(plugins, dict) or not all(
		name and isinstance(entry, dict) and entry.get('name') == name
		for name, entry in plugins.items()
	):
		raise ValueError('Invalid plugin entries in sync fixture')


def _valid_settings(path: str, document: object) -> bool:
	if not path.startswith(SETTINGS_PREFIX) or not isinstance(document, dict):
		return False
	os_name, separator, kind = path.removeprefix(SETTINGS_PREFIX).partition('/')
	revision = document.get('revision')
	updated_at = document.get('updated_at')
	return (
		bool(os_name and separator and kind) and '/' not in kind
		and document.get('os') == os_name and document.get('kind') == kind
		and type(revision) is int and revision > 0
		and isinstance(updated_at, str) and bool(updated_at)
		and isinstance(document.get('content'), (dict, list))
	)


def _write_json_atomic(
	path: Path, data: object, *, replace_attempts: int = 1,
) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	temporary_path = None
	try:
		with NamedTemporaryFile(
			mode='w', encoding='utf-8', newline='\n', dir=path.parent,
			prefix=f'.{path.name}.', delete=False,
		) as temporary:
			temporary_path = Path(temporary.name)
			json.dump(data, temporary, indent=2, allow_nan=False)
			temporary.write('\n')
		# A driver reader can briefly block replacement of the state file on Windows.
		for attempts_left in range(replace_attempts - 1, -1, -1):
			try:
				temporary_path.replace(path)
				break
			except PermissionError:
				if not attempts_left:
					raise
				sleep(_REPLACE_RETRY_INTERVAL_S)
	finally:
		if temporary_path is not None:
			temporary_path.unlink(missing_ok=True)
