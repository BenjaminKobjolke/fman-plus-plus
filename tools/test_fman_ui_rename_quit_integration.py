"""Exercise the Windows driver's Rename and Quit workflow in a private fman."""

from collections.abc import Callable
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless

import psutil

sys.path.insert(0, str(Path(__file__).resolve().with_name('fman_ui')))
from bounded_wait import Timing
from file_contents import resolve_file_url
from fixtures import FIXTURE_FOLDER
from session_reaper import SESSION_FILE
from session_select import CURRENT_FILE, is_session_id


_DRIVER = Path(__file__).resolve().with_name('fman_ui') / 'fman_ui.py'
_LAUNCH_TIMEOUT = 90
_COMMAND_TIMEOUT = 10
_CLOSE_TIMEOUT = 180
_OBSERVATION_TIMING = Timing(5)
_QUIT_TIMEOUT = 10
_ENDPOINT_TIMEOUT = 2
_RENAMED = 'renamed-fixture'
_PAYLOAD_FILE = 'payload.txt'
_PAYLOAD = b'fixture bytes'


class RenameQuitCase(TestCase):
	"""Exercise folder size, Rename and Quit against a fresh isolated session."""

	def setUp(self) -> None:
		# The watcher may move TEMP to a work drive with a large Recycle Bin.
		local_app_data = os.environ.get('LOCALAPPDATA')
		user_temp = Path(local_app_data) / 'Temp' if local_app_data else None
		temporary = Path(self.enterContext(TemporaryDirectory(
			prefix='fman-rename-quit-',
			dir=user_temp if user_temp and user_temp.is_dir() else None))).resolve()
		self._environment = {
			**os.environ, 'TEMP': str(temporary), 'TMP': str(temporary),
			'FMAN_PYTHON': sys.executable, 'QT_QPA_PLATFORM': 'offscreen',
		}
		self._root = temporary / 'fman-ui'
		self._session_id = None

	def _exercise_rename_quit(self,
			check_launch: Callable[[dict], None] | None = None) -> None:
		settings = json.dumps({
			'selection_summary_folder_sizes': True,
			'selection_summary_location': 'window',
		})
		before = self._recorded_sessions()
		try:
			result = self._invoke('launch', '--core-settings', settings,
				timeout=_LAUNCH_TIMEOUT)
			launch = self._read_result(result)
			self._session_id = launch.get('session_id')
			self.assertEqual(0, result.returncode, launch.get('error'))
			self.assertTrue(is_session_id(self._session_id))
			if check_launch is not None:
				check_launch(launch)
			root = self._root / self._session_id
			left = Path(launch['left'])
			profile = Path(launch['profile'])
			self.assertEqual(root, left.parent)
			self.assertEqual(root, profile.parent)
			current = self._root / CURRENT_FILE
			self.assertEqual(self._session_id,
				json.loads(current.read_bytes())['session_id'])
			local = json.loads((profile / 'Local' / 'Settings.json').read_bytes())
			self.assertFalse(local.get('windows_system_context_menu', False))
			self.assertIsNone(self._command('dialog')['dialog'])
			process = psutil.Process(launch.get('fman_pid', launch['pid']))
			started = launch.get('fman_start_time', launch['start_time'])
			self.assertAlmostEqual(started, process.create_time(), delta=1)
			self._rename_fixture(left)
			self._quit_from_palette()
			self.assertIn(process.wait(timeout=_QUIT_TIMEOUT), (0, None))
			with self.assertRaises((ConnectionRefusedError, TimeoutError)):
				with socket.create_connection(('127.0.0.1', launch['port']),
						timeout=_ENDPOINT_TIMEOUT):
					self.fail('The scripting port is still listening after Quit.')
		finally:
			# A failed launch can leave a new record without returning its ID.
			new = self._recorded_sessions() - before
			if is_session_id(self._session_id) and self._session_id not in before:
				new.add(self._session_id)
			with ExitStack() as cleanup:
				for session_id in sorted(new):
					cleanup.callback(self._close_session, session_id)
		self.assertFalse(root.exists())
		self.assertFalse(current.exists())

	def _recorded_sessions(self) -> set[str]:
		return {path.parent.name for path in self._root.glob(f'*/{SESSION_FILE}')
			if is_session_id(path.parent.name)}

	def _close_session(self, session_id: str) -> None:
		result = self._invoke('close', '--session', session_id, timeout=_CLOSE_TIMEOUT)
		closed = self._read_result(result)
		self.assertEqual(0, result.returncode, closed)
		self.assertTrue(closed['ok'])

	def _quit_from_palette(self) -> None:
		self._command('keys', 'Ctrl+Shift+P')
		palette = self._command('dialog')['dialog']
		self.assertIsNotNone(palette)
		self.assertEqual('Quicksearch', palette['type'], palette)
		self.assertEqual('Command Palette', palette['title'])
		self._command('type', 'Quit')
		palette = self._command('dialog')['dialog']
		self.assertIsNotNone(palette)
		self.assertEqual(('Quicksearch', '>Quit'),
			(palette['type'], palette.get('value')), palette)
		index = palette['current_index']
		self.assertIsNotNone(index)
		self.assertEqual('Quit', palette['items'][index]['title'])
		self._command('keys', 'Return')

	def _rename_fixture(self, left: Path) -> None:
		source = left / FIXTURE_FOLDER
		destination = left / _RENAMED
		self.assertFalse(destination.exists())
		(source / _PAYLOAD_FILE).write_bytes(_PAYLOAD)
		self._select_and_clear_folder()
		self._command('click', '--file', FIXTURE_FOLDER, '--right')
		menu = self._command('context-menu')
		rename = [action for action in menu['actions']
			if action['caption'] == 'Rename']
		self.assertEqual(1, len(rename), menu['actions'])
		self.assertTrue(rename[0]['enabled'] and rename[0]['visible'])
		self.assertTrue(self._command('choose-context-menu',
			'--menu-id', menu['menu_id'], '--action-id', rename[0]['action_id'])['ok'])
		editor = self._command('dialog')['dialog']
		self.assertIsNotNone(editor)
		self.assertEqual(('RenameEditor', FIXTURE_FOLDER),
			(editor['type'], editor['value']))
		self._command('keys', 'Ctrl+A')
		self._command('type', _RENAMED)
		self.assertEqual(_RENAMED, self._command('dialog')['dialog']['value'])
		self._command('keys', 'Return')
		state = self._command('state')
		_, original = resolve_file_url(state, 0, FIXTURE_FOLDER)
		_, renamed = resolve_file_url(state, 0, _RENAMED)
		self.assertTrue(_OBSERVATION_TIMING.phase().wait_until(
			lambda: _shows_rename(self._command('files')['files'], original, renamed)),
			'The left pane listing did not update after Rename.')
		self.assertFalse(source.exists())
		self.assertEqual(_PAYLOAD, (destination / _PAYLOAD_FILE).read_bytes())
		self.assertIsNone(self._command('dialog')['dialog'])

	def _select_and_clear_folder(self) -> None:
		self._command('click', '--file', FIXTURE_FOLDER)
		self._command('keys', 'Space')
		state = self._command('state')
		_, folder = resolve_file_url(state, 0, FIXTURE_FOLDER)
		self.assertEqual([folder], state['panes'][0]['selection'])
		summary = f'1 folder selected, {len(_PAYLOAD)} B'
		self.assertTrue(_OBSERVATION_TIMING.phase().wait_until(
			lambda: self._command('status')['current_text'] == summary),
			f'The status bar did not show {summary!r}.')
		self.assertIsNone(self._command('dialog')['dialog'])
		self._command('keys', 'Ctrl+D')
		self._command('click', '--file', 'visible.txt')
		state = self._command('state')
		_, other = resolve_file_url(state, 0, 'visible.txt')
		self.assertEqual((other, []),
			(state['panes'][0]['cursor'], state['panes'][0]['selection']))

	def _command(self, *args: str, timeout: int = _COMMAND_TIMEOUT) -> dict:
		assert self._session_id is not None
		result = self._invoke(*args, '--session', self._session_id, timeout=timeout)
		response = self._read_result(result)
		self.assertEqual(0, result.returncode, (args, response))
		return response

	def _invoke(self, *args: str, timeout: int) -> subprocess.CompletedProcess[str]:
		return subprocess.run([sys.executable, str(_DRIVER), *args],
			env=self._environment, capture_output=True, encoding='utf-8',
			timeout=timeout)

	def _read_result(self, result: subprocess.CompletedProcess[str]) -> dict:
		self.assertTrue(result.stdout, result.stderr)
		return json.loads(result.stdout)


@skipUnless(os.name == 'nt', 'Windows driver integration')
class RenameQuitIntegrationTest(RenameQuitCase):
	def test_rename_through_context_menu_and_quit_through_palette(self) -> None:
		self._exercise_rename_quit()


def _shows_rename(files: list[str], original: str, renamed: str) -> bool:
	return renamed in files and original not in files


if __name__ == '__main__':
	main(verbosity=2)
