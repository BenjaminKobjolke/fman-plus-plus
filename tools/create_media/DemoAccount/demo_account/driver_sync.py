"""Activate the synthetic account only inside the driver's owned profile."""

from collections.abc import Callable
from dataclasses import dataclass
from os import getenv
from pathlib import Path

import fman
from core import fman_account

from . import _install_substitutions, _memory_keyring, _substitutions_installed
from .driver_sync_names import (
	KEYRING_BACKEND_ENV, NULL_KEYRING_BACKEND, SYNC_CONTROL_FILE,
	SYNC_DOCUMENTS_FILE, SYNC_OWNERSHIP_FILE, SYNC_PLUGIN_DIRECTORY, SYNC_PROFILE_ENV,
	SYNC_STATE_FILE, is_sync_id, read_json_object, sync_file_path,
)
from .driver_sync_observer import SyncObserver
from .driver_sync_scenarios import SyncScenarios
from .driver_sync_store import SyncDocumentStore, SyncStateStore
from .fake_api import DEMO_TOKEN
from .sync_fixture import SyncFixture


_DATA_DIRECTORY_ENV = 'FMAN_DATA_DIRECTORY'
_OWNERSHIP_ERROR = 'Desktop sync fixture requires a launcher-owned DemoAccount profile'


@dataclass(frozen=True)
class _OwnedProfile:
	"""The profile and identity verified against the driver ownership file."""

	path: Path
	session_id: str


def activate(plugin_file: Path) -> Callable[[], None]:
	"""Start the synthetic sign-in before the pane listener runs either command."""
	owned = _require_owned_profile(plugin_file)
	state_store = SyncStateStore(owned.path, owned.session_id)
	state_store.validate_previous()
	documents = SyncDocumentStore(owned.path, owned.session_id)
	initial = documents.load()
	state = state_store.new_state(initial)

	def close_fixture() -> None:
		fixture.close()

	observer = SyncObserver(
		fman._get_app_ctxt(), state_store, state, close_fixture,
	)
	fixture = SyncFixture(
		_memory_keyring.clear, document_store=documents,
		hold_provider=observer.wait_for_request,
	)
	scenarios = SyncScenarios(owned.path, fixture)

	def respond_to_sync(
		method: str, path: str, body: object,
	) -> tuple[int, dict[str, object]] | None:
		response = fixture.respond(method, path, body)
		if response is not None:
			observer.record_request(method, path, response[1])
		return response

	try:
		_install_substitutions(respond_to_sync)
		if not _substitutions_installed():
			raise RuntimeError('Desktop sync fixture substitutions were not installed')
		fman_account.save_token(DEMO_TOKEN)
		observer.start()
	except Exception:
		fixture.close()
		raise
	return lambda: observer.prepare(scenarios.prepare)


def _require_owned_profile(plugin_file: Path) -> _OwnedProfile:
	marker = getenv(SYNC_PROFILE_ENV)
	configured = getenv(_DATA_DIRECTORY_ENV)
	profile = Path(fman.DATA_DIRECTORY)
	if not (
		marker and configured and profile.is_absolute()
		and Path(marker).is_absolute() and Path(configured).is_absolute()
		and profile.name == 'profile' and is_sync_id(profile.parent.name)
	):
		raise RuntimeError(_OWNERSHIP_ERROR)

	# Resolve the driver root first so desktop temp-directory aliases are harmless,
	# while a linked session, profile or copied plugin cannot redirect activation.
	session = profile.parent.parent.resolve() / profile.parent.name
	expected_profile = session / profile.name
	expected_plugin = expected_profile / SYNC_PLUGIN_DIRECTORY / '__init__.py'
	if not (
		profile.resolve() == Path(marker).resolve() == Path(configured).resolve()
		== expected_profile and plugin_file.resolve() == expected_plugin
	):
		raise RuntimeError(_OWNERSHIP_ERROR)

	for name in (SYNC_CONTROL_FILE, SYNC_STATE_FILE, SYNC_DOCUMENTS_FILE):
		sync_file_path(expected_profile, name)

	owner_path = sync_file_path(expected_profile, SYNC_OWNERSHIP_FILE)
	owner = read_json_object(owner_path, 'ownership file')
	if owner is None or owner.get('session_id') != session.name:
		raise RuntimeError(_OWNERSHIP_ERROR)
	if getenv(KEYRING_BACKEND_ENV) != NULL_KEYRING_BACKEND:
		raise RuntimeError('Desktop sync fixture requires the launcher null keyring')
	_reject_external_links(expected_profile)
	return _OwnedProfile(expected_profile, session.name)


def _reject_external_links(profile: Path) -> None:
	# Core also reads and writes user settings and sync history during startup.
	# Visit ordinary directories once, without following junctions or symlink cycles.
	directories = [profile]
	while directories:
		for entry in directories.pop().iterdir():
			if entry.is_symlink() or entry.is_junction():
				if not entry.resolve().is_relative_to(profile):
					raise RuntimeError('Sync fixture profile has an external link')
			elif entry.is_dir():
				directories.append(entry)
