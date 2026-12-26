"""Own subprocesses and temporary profiles for the signed-in sync tests."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from session_reaper import SESSION_FILE
from session_select import is_session_id
from sync_fixture_args import SYNC_FIXTURE_FLAG


_DRIVER = Path(__file__).resolve().with_name('fman_ui') / 'fman_ui.py'
_START_TIMEOUT = 120
_CLOSE_TIMEOUT = 75
_COMMAND_TIMEOUT = 20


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
	def _session(self) -> Iterator[str]:
		before = set(self._root.glob('*/' + SESSION_FILE))
		session = None
		try:
			launch = self._invoke('launch', SYNC_FIXTURE_FLAG, timeout=_START_TIMEOUT)
			session = launch.get('session_id')
			self.assertTrue(is_session_id(session))
			self.assertEqual(self._profile(session), Path(launch['profile']))
			yield session
		finally:
			# Recover metadata for a partial launch if the driver was interrupted
			# before it could return a session ID or clean up on its own.
			new_metadata = set(self._root.glob('*/' + SESSION_FILE)) - before
			sessions = {metadata.parent.name for metadata in new_metadata}
			if is_session_id(session):
				sessions.add(session)
			with ExitStack() as cleanup:
				for session_id in sorted(sessions):
					cleanup.callback(self._close, session_id)

	def _close(self, session: str) -> None:
		self.assertTrue(self._call(session, 'close', timeout=_CLOSE_TIMEOUT)['ok'])

	def _restart(self, session: str) -> None:
		self._call(session, 'restart', '--restore-panes', timeout=_START_TIMEOUT)

	def _profile(self, session: str) -> Path:
		return self._root / session / 'profile'

	def _call(self, session: str, *args: str, timeout: int = _COMMAND_TIMEOUT) -> dict:
		return self._invoke(*args, '--session', session, timeout=timeout)

	def _invoke(self, *args: str, timeout: int) -> dict:
		result = subprocess.run(
			[sys.executable, str(_DRIVER), *args], env=self._environment,
			capture_output=True, encoding='utf-8', timeout=timeout)
		self.assertTrue(result.stdout, (args, result.stderr))
		response = json.loads(result.stdout)
		self.assertEqual(0, result.returncode, (args, response.get('error')))
		return response
