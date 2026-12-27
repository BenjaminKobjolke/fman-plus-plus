"""Own subprocesses and temporary profiles for the signed-in sync tests."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from unittest import TestCase

from bounded_wait import Timing
from fixtures import CORE_SETTINGS_PATH
from fman_impl_loader import load_driver_sync_names
from session_reaper import SESSION_FILE
from session_select import is_session_id
from sync_fixture_args import (
	SYNC_FIXTURE_FLAG, SYNC_FIXTURE_HOLD, SYNC_FIXTURE_PREPARE, SYNC_FIXTURE_STATE,
)
from sync_result_check_args import ResultMode, SYNC_RESULT_CHECK

if TYPE_CHECKING:
	from create_media.DemoAccount.demo_account.driver_sync_names import SyncScenario


_DRIVER = Path(__file__).resolve().with_name('fman_ui') / 'fman_ui.py'
_START_TIMEOUT = 120
_COMMAND_TIMEOUT = 20
SYNC_CLOSE_TIMEOUT = 180
SYNC_DIALOG_SETTING = 'sync_result_dialog'
SYNC_OBSERVATION_TIMING = Timing(10)
SYNC_NAMES = load_driver_sync_names()
_KEYWORDS_FILE = 'Command Keywords (Windows).json'
_PLUGIN_NAME = 'SyncFixturePlugin'


def result_check_args(
	held: dict, target: str, mode: ResultMode, text: str,
) -> list[str]:
	return [SYNC_RESULT_CHECK, '--hold-id', held['hold_id'], '--target', target,
		'--expect', mode.value, '--contains', text]


class SyncFixtureSessionCase(TestCase):
	"""Start real fman and close even sessions whose launch response was lost."""

	def setUp(self) -> None:
		# Close may scan the Recycle Bin on the volume that contains the session.
		local_app_data = os.environ.get('LOCALAPPDATA')
		user_temp = Path(local_app_data) / 'Temp' if local_app_data else None
		temp = Path(self.enterContext(TemporaryDirectory(
			prefix='fman-sync-integration-',
			dir=user_temp if user_temp and user_temp.is_dir() else None))).resolve()
		self._root = temp / 'fman-ui'
		self._environment = {
			**os.environ, 'TEMP': str(temp), 'TMP': str(temp),
			'FMAN_PYTHON': sys.executable, 'QT_QPA_PLATFORM': 'offscreen',
		}

	@contextmanager
	def _session(self, *args: str) -> Iterator[str]:
		before = set(self._root.glob('*/' + SESSION_FILE))
		session = None
		try:
			result = self._invoke(
				'launch', SYNC_FIXTURE_FLAG, *args, timeout=_START_TIMEOUT)
			launch = self._read_result(result)
			session = launch.get('session_id')
			self.assertEqual(0, result.returncode, launch.get('error'))
			self.assertTrue(is_session_id(session))
			self.assertEqual(self._profile(session), Path(launch['profile']))
			yield session
		finally:
			if is_session_id(session):
				self._close(session)
			else:
				# This test owns the temp root, so a new record can identify a
				# partial launch whose response was lost.
				new_metadata = set(self._root.glob('*/' + SESSION_FILE)) - before
				with ExitStack() as cleanup:
					for metadata in sorted(new_metadata):
						cleanup.callback(self._close, metadata.parent.name)

	def _close(self, session: str) -> None:
		self.assertTrue(self._call(session, 'close', timeout=SYNC_CLOSE_TIMEOUT)['ok'])

	def _restart(self, session: str) -> None:
		self._call(session, 'restart', '--restore-panes', timeout=_START_TIMEOUT)

	def _profile(self, session: str) -> Path:
		return self._root / session / 'profile'

	def _call(self, session: str, *args: str, timeout: int = _COMMAND_TIMEOUT) -> dict:
		result = self._invoke(*args, '--session', session, timeout=timeout)
		response = self._read_result(result)
		self.assertEqual(0, result.returncode, (args, response))
		return response

	def _driver_command(self, *args: str) -> list[str]:
		return [sys.executable, str(_DRIVER), *args]

	def _invoke(
		self, *args: str, timeout: int = _COMMAND_TIMEOUT,
	) -> subprocess.CompletedProcess[str]:
		return subprocess.run(self._driver_command(*args), env=self._environment,
			capture_output=True, encoding='utf-8', timeout=timeout)

	def _read_result(self, result: subprocess.CompletedProcess[str]) -> dict:
		self.assertTrue(result.stdout, result.stderr)
		return json.loads(result.stdout)

	def _start_held_sync(self, session: str, target: str) -> dict:
		armed = self._call(session, SYNC_FIXTURE_HOLD, '--target', target)
		title = 'Sync ' + target
		# The palette returns while the matching worker is paused at the fake account.
		self._call(session, 'keys', 'Ctrl+Shift+P')
		self._call(session, 'type', title)
		palette = self._call(session, 'dialog')['dialog']
		self.assertEqual('Quicksearch', palette['type'])
		self.assertEqual(title, palette['items'][palette['current_index']]['title'])
		self._call(session, 'keys', 'Return')

		def held_state() -> dict | None:
			state = self._state(session)
			return state if state['hold'] == 'held' else None

		held = SYNC_OBSERVATION_TIMING.phase().poll(held_state)
		self.assertIsNotNone(held, armed)
		self.assertEqual(armed['hold_id'], held['hold_id'])
		start = self._call(session, 'status')
		self.assertTrue(start['active'] and start['visible'], start)
		self.assertEqual(f'Syncing {target}...', start['current_text'])
		self.assertIsNone(self._call(session, 'dialog')['dialog'])
		return held

	def _keywords_path(self, session: str) -> Path:
		return self._profile(session).joinpath(*CORE_SETTINGS_PATH[:-1], _KEYWORDS_FILE)

	def _documents(self, session: str) -> dict:
		path = SYNC_NAMES.sync_file_path(
			self._profile(session), SYNC_NAMES.SYNC_DOCUMENTS_FILE)
		documents = json.loads(path.read_bytes())
		self.assertEqual(session, documents['session_id'])
		return documents

	def _remote_keywords(self, session: str) -> dict:
		document, = (doc for doc in self._documents(session)['settings'].values()
			if doc['kind'] == 'command_keywords')
		return document

	def _assert_plugin_awaits_upload(self, session: str) -> None:
		plugin = self._profile(session) / 'Plugins' / 'Third-party' / _PLUGIN_NAME
		self.assertTrue((plugin / 'Plugin.json').is_file())
		self.assertNotIn(_PLUGIN_NAME, self._documents(session)['plugins'])

	def _assert_uploaded_plugin(self, session: str) -> None:
		entry = self._documents(session)['plugins'][_PLUGIN_NAME]
		self.assertEqual((_PLUGIN_NAME, 'catalog'), (entry['name'], entry['source']))

	def _state(self, session: str) -> dict:
		state = self._call(session, SYNC_FIXTURE_STATE)
		self.assertEqual(session, state['session_id'])
		return state

	def _startup(self, session: str) -> dict:
		def startup_state() -> dict | None:
			state = self._state(session)
			return state if state['startup'] is not None else None

		state = SYNC_OBSERVATION_TIMING.phase().poll(startup_state)
		self.assertIsNotNone(state, 'Both startup sync commands must complete.')
		return state

	def _prepare(self, session: str, scenario: 'SyncScenario') -> str:
		result = self._call(session, SYNC_FIXTURE_PREPARE, '--scenario', scenario.value)
		self.assertIsNone(result['error'])
		self.assertEqual(result, self._state(session)['preparation'])
		return result['request_id']
