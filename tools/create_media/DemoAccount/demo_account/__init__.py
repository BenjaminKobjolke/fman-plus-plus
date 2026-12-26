"""Demo-only account fake, seeded for the account and manual-sync recordings.

This plugin is never shipped with fman.
"""

from os import getenv
from pathlib import Path
from urllib.parse import urlsplit

import keyring
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError
from PyQt5.QtWidgets import QApplication

from core import fman_account, fman_api
from fman import DATA_DIRECTORY, PLATFORM

from .fake_api import DEMO_TOKEN, FakeResponse, respond
from .sync_fixture import SyncFixture


_PROFILE_ENV = 'FMAN_MANUAL_SYNC_PROFILE'
_NULL_KEYRING = 'keyring.backends.null.Keyring'
_active_sync: SyncFixture | None = None


class _MemoryKeyring(KeyringBackend):
	"""Empty credential store local to the demo process."""

	def __init__(self):
		super().__init__()
		self._passwords = {}

	def get_password(self, service, username):
		return self._passwords.get((service, username))

	def set_password(self, service, username, password):
		self._passwords[(service, username)] = password

	def delete_password(self, service, username):
		try:
			del self._passwords[(service, username)]
		except KeyError:
			raise PasswordDeleteError(service, username) from None

	def clear(self) -> None:
		self._passwords.clear()


class _FakeSession:
	"""Route every account API request to the in-memory fake."""

	def get(self, url, **kwargs):
		return self._respond('get', url, kwargs)

	def post(self, url, **kwargs):
		return self._respond('post', url, kwargs)

	def put(self, url, **kwargs):
		return self._respond('put', url, kwargs)

	def delete(self, url, **kwargs):
		return self._respond('delete', url, kwargs)

	@staticmethod
	def _respond(method: str, url: str, kwargs: dict[str, object]) -> FakeResponse:
		path, body = urlsplit(url).path, kwargs.get('json')
		fixture = _active_sync
		response = None if fixture is None else fixture.respond(method, path, body)
		status, data = respond(method, path, body) if response is None else response
		return FakeResponse(status, data)


_memory_keyring = _MemoryKeyring()
keyring.set_keyring(_memory_keyring)

_original_api_init = fman_api.FmanApiClient.__init__


def _fake_api_init(self, token=None, base_url=None, session=None):
	_original_api_init(
		self, token=token, base_url=base_url, session=_FakeSession()
	)


fman_api.FmanApiClient.__init__ = _fake_api_init


class _NoBrowser:
	@staticmethod
	def openUrl(url):
		return True


fman_account.QDesktopServices = _NoBrowser


def _require_owned_profile() -> None:
	profile = Path(DATA_DIRECTORY).resolve()
	owned = getenv(_PROFILE_ENV)
	configured = getenv('FMAN_DATA_DIRECTORY')
	plugin_dir = profile / 'Plugins/User/DemoAccount/demo_account'
	if not (
		owned and configured
		and Path(owned).resolve() == Path(configured).resolve() == profile
		and profile.name.startswith('fman-manual-sync-')
		and Path(__file__).resolve().parent == plugin_dir
	):
		raise RuntimeError('Manual sync requires a launcher-owned DemoAccount profile')


def prepare_sync(*, changed_settings: bool = False) -> SyncFixture:
	"""Start a synthetic sign-in only after proving both demo substitutions."""
	from core.plugin_list import PluginOs
	from core.settings import SETTINGS_FILE, save_setting
	from core.settings_sync import SyncedSettingsKind
	from core.sync_result import SYNC_RESULT_DIALOG_SETTING

	global _active_sync
	_require_owned_profile()
	if (
		getenv('PYTHON_KEYRING_BACKEND') != _NULL_KEYRING
		or keyring.get_keyring() is not _memory_keyring
		or fman_account.FmanApiClient is not fman_api.FmanApiClient
		or fman_api.FmanApiClient.__init__ is not _fake_api_init
	):
		raise RuntimeError('Manual sync requires the fake transport and memory keyring')
	if _active_sync is not None:
		raise RuntimeError('A manual sync fixture is already active')

	fixture = _active_sync = SyncFixture(_clear_sync)
	try:
		save_setting(SETTINGS_FILE, SYNC_RESULT_DIALOG_SETTING, False)
		fman_account.save_token(DEMO_TOKEN)
		if changed_settings:
			kind = SyncedSettingsKind.COMMAND_KEYWORDS
			fman_api.FmanApiClient(DEMO_TOKEN).put_settings(
				PluginOs(PLATFORM).value, kind.value, None, {'copy': ['example']},
			)
	except Exception:
		fixture.close()
		raise
	return fixture


def _clear_sync() -> None:
	global _active_sync
	_memory_keyring.clear()
	_active_sync = None


def _suppress_startup_sync() -> None:
	from core.commands import fman_account as commands

	_require_owned_profile()
	previous = commands._STARTUP_SYNC_STARTED
	commands._STARTUP_SYNC_STARTED = True

	def restore() -> None:
		if _active_sync is not None:
			_active_sync.close()
		commands._STARTUP_SYNC_STARTED = previous

	QApplication.instance().aboutToQuit.connect(restore)


if getenv(_PROFILE_ENV):
	_suppress_startup_sync()
