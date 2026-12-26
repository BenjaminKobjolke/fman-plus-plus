"""Verify timer-driven capture and run real Core commands in a new profile."""

import json
import os
import sys
from pathlib import Path
from shutil import copytree
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from automated_screenshot_connector import DemoClient

from .test_demo_manual_sync_setup import ID, ROOT, STILLS


class ManualSyncDemoTest(TestCase):
	def test_real_commands_and_presentation_in_disposable_process(self):
		with TemporaryDirectory() as directory:
			root = Path(directory).resolve()
			profile = root / 'fman-manual-sync-test'
			profile.mkdir()
			copytree(ROOT / 'tools/create_media/DemoAccount',
					 profile / 'Plugins/User/DemoAccount')
			result = run(
				[sys.executable, '-X', 'faulthandler', '-m', __name__, str(root)],
				cwd=ROOT, capture_output=True, text=True, errors='replace', timeout=25,
				env=dict(
					os.environ, FMAN_DATA_DIRECTORY=str(profile),
					FMAN_MANUAL_SYNC_PROFILE=str(profile),
					PYTHON_KEYRING_BACKEND='keyring.backends.null.Keyring',
					PYTHONPATH=os.pathsep.join(map(str, (
						ROOT / 'src/main/python', ROOT / 'src/unittest/python',
					))),
					QT_QPA_PLATFORM='offscreen',
				),
			)
			self.assertEqual(0, result.returncode, result.stdout + result.stderr)
			evidence = json.loads((root / 'captures.json').read_text('utf-8'))
			self.assertEqual(STILLS, tuple(item['name'] for item in evidence))
			self.assertEqual('Settings sync: updated command keywords',
							 evidence[1]['text'])
			self.assertEqual('Settings are up to date', evidence[6]['dialog'])
			self.assertEqual('Plugins are up to date', evidence[8]['dialog'])
			for index in (6, 8):
				self.assertFalse(evidence[index]['active'])
			for index in (0, 2, 5, 7):
				self.assertTrue(evidence[index]['visible'])
				self.assertIsNone(evidence[index]['dialog'])
			for index, toggle in ((4, True), (9, False)):
				self.assertEqual(toggle, evidence[index]['dialog_mode'])
				self.assertIsNone(evidence[index]['dialog'])
			for name in ('Settings Sync.json', 'Plugin Sync.json'):
				self.assertTrue((profile / 'Local' / name).is_file())
			synced = list((profile / 'Plugins/User/Settings').glob(
				'Command Keywords*.json'
			))
			self.assertEqual(1, len(synced))
			self.assertTrue(json.loads(synced[0].read_text('utf-8')))

	def test_wrong_or_invisible_text_times_out_and_releases_gate(self):
		states = (('Unexpected text', True), ('Syncing settings...', False))
		for text, visible in states:
			with self.subTest(text=text, visible=visible):
				self._exercise_observer(text, visible, cancel=False)

	def test_cancelling_stops_the_timer_and_releases_the_gate(self):
		self._exercise_observer('Syncing settings...', False, cancel=True)

	def _exercise_observer(self, text: str, visible: bool, *, cancel: bool) -> None:
		from PyQt5.QtTest import QTest
		from PyQt5.QtWidgets import QApplication, QWidget
		from fman.impl.demo_manual_sync import ManualSyncDemo
		from fman.impl.demo_scripts_manual_sync import MANUAL_SYNC_CLIPS
		from fman.impl.plugins import CommandCallback, PluginSupport
		from fman.impl.scripting.automation import AutomationActions
		from fman.impl.status_message_state import StatusMessageState
		from unittest.mock import Mock

		app = QApplication.instance() or QApplication([])
		state = StatusMessageState()

		class Window(QWidget):
			def get_status_snapshot(self):
				return state.snapshot(text, True, visible)

		window = Window()
		fixture = Mock(spec_set=['arm', 'close'])
		client = Mock(spec_set=DemoClient)
		screenshots = Mock(spec_set=AutomationActions)
		callback = Mock(spec_set=CommandCallback)
		commands = Mock(spec_set=PluginSupport)
		commands.run_application_command.side_effect = lambda _: state.show(text)
		advance, fail = Mock(), Mock()
		screenshots.screenshot_png.return_value = b'png'
		observer = ManualSyncDemo(
			window, client, screenshots, advance, fail, commands, callback,
			prepare=lambda: fixture, timeout_s=0.1,
		)
		if cancel:
			observer.run(MANUAL_SYNC_CLIPS[ID].steps[0])
			for _ in range(50):
				if fixture.arm.called:
					break
				QTest.qWait(20)
			observer.close()
			client.send_screenshot.assert_not_called()
		else:
			with self.assertLogs('fman.impl.demo_manual_sync', level='ERROR') as log:
				observer.run(MANUAL_SYNC_CLIPS[ID].steps[0])
				for _ in range(50):
					if fail.called:
						break
					QTest.qWait(20)
			self.assertIn(repr(text), log.output[0])
			client.send_screenshot.assert_called_once_with(
				'manual-sync-settings-status-start-diagnostic', png=b'png',
			)
		advance.assert_not_called()
		fixture.arm.return_value.release.assert_called_once()
		fixture.close.assert_called_once()
		callback.remove_listener.assert_called_once_with(observer)
		QTest.qWait(120)
		self.assertEqual(0 if cancel else 1, fail.call_count)
		observer.close()
		window.close()
		self.assertIsNotNone(app)


class CommandCompletion:
	name: str | None = None

	def before_command(self, name: str) -> None:
		pass

	def after_command(self, name: str) -> None:
		self.name = name


class Recorder(DemoClient):
	"""Check the disposable profile and collect what the demo would send."""

	def __init__(self, context, root: Path) -> None:
		self._context = context
		self._root = root
		self.captures: list[dict] = []

	def send_started(self, _id: int, _hwnd: int) -> None:
		import demo_account
		import keyring
		from core import fman_account, fman_api

		with patch.object(fman_account, 'save_token') as save:
			with patch.dict(os.environ, {'FMAN_MANUAL_SYNC_PROFILE': str(self._root)}):
				with TestCase().assertRaises(RuntimeError):
					demo_account.prepare_sync()
			with patch.object(keyring, 'get_keyring', return_value=object()):
				with TestCase().assertRaises(RuntimeError):
					demo_account.prepare_sync()
			with patch.object(fman_api.FmanApiClient, '__init__', object()):
				with TestCase().assertRaises(RuntimeError):
					demo_account.prepare_sync()
			save.assert_not_called()
		if fman_account.is_signed_in():
			raise AssertionError('The focused demo did not start signed out')
		self._check_signed_out_and_silent(demo_account)

	def _check_signed_out_and_silent(self, demo_account) -> None:
		listener = CommandCompletion()
		self._context.command_callback.add_listener(listener)
		try:
			commands = ('SyncSettings', 'SyncPlugins')
			for name in commands:
				before = self._context.main_window.get_status_snapshot().message_id
				self._run_command(name, False, listener)
				status = self._context.main_window.get_status_snapshot()
				assert status.message_id > before and status.visible, status
				assert status.current_text == 'Signed out of fman account', status
			fixture = demo_account.prepare_sync()
			try:
				self._check_fake_sessions()
				before = self._context.main_window.get_status_snapshot().message_id
				for name in commands:
					self._run_command(name, True, listener)
				status = self._context.main_window.get_status_snapshot()
				assert status.message_id == before, status
			finally:
				fixture.close()
		finally:
			self._context.command_callback.remove_listener(listener)

	def _check_fake_sessions(self) -> None:
		from core.fman_api import FmanApiClient, FmanApiError
		from demo_account.fake_api import DEMO_TOKEN

		first = FmanApiClient(DEMO_TOKEN)
		with TestCase().assertRaisesRegex(FmanApiError, 'HTTP 503'):
			first._request('get', '/api/v1/unknown')
		first.put_settings('Windows', 'command_keywords', None, {})
		second = FmanApiClient(DEMO_TOKEN)
		doc = second.get_settings('Windows', 'command_keywords')
		assert doc.revision == 1 and doc.content == {}, doc

	def _run_command(
		self, name: str, silent: bool, listener: CommandCompletion
	) -> None:
		from PyQt5.QtTest import QTest

		listener.name = None
		command = 'sync_settings' if name == 'SyncSettings' else 'sync_plugins'
		self._context.application_command_registry.execute_command(
			command, {'silent': silent},
		)
		for _ in range(100):
			if listener.name == name:
				return
			QTest.qWait(10)
		raise AssertionError(f'Command did not finish: {name}')

	def send_screenshot(self, name: str, *, png: bytes) -> None:
		from PyQt5.QtWidgets import QMessageBox
		from core.sync_result import is_enabled

		assert png.startswith(b'\x89PNG')
		window = self._context.main_window
		status = window.get_status_snapshot()
		dialogs = [
			box.text() for box in window.findChildren(QMessageBox)
			if box.isVisible()
		]
		self.captures.append({
			'name': name, 'text': status.current_text, 'visible': status.visible,
			'active': status.active, 'dialog': next(iter(dialogs), None),
			'dialog_mode': is_enabled(),
		})

	def send_ended(self, _id: int) -> None:
		from core.fman_account import is_signed_in
		from core.settings import SETTINGS_FILE, user_settings_path

		assert not is_signed_in()
		saved = Path(user_settings_path(SETTINGS_FILE))
		assert json.loads(saved.read_text('utf-8'))['sync_result_dialog'] is False
		(self._root / 'captures.json').write_text(json.dumps(self.captures), 'utf-8')

	def close(self) -> None:
		pass


def _record_isolated_demo(root: Path) -> None:
	"""Use the real demo, replacing only the connector's outgoing recording sink."""
	from fman.impl.application_context import get_application_context

	context = get_application_context()
	recorder = Recorder(context, root)

	sys.argv = [
		'fman', '--automation-demo', str(ID), '--automation-demo-port', '5050',
		'--automation-demo-width', '1280', '--automation-demo-height', '800',
		str(root), str(root),
	]
	with patch(
		'automated_screenshot_connector.DemoClient', lambda _port: recorder
	), patch(
		'requests.sessions.Session.request',
		side_effect=AssertionError('The disposable recording used real HTTP'),
	):
		code = context.run()
	if not (root / 'captures.json').exists():
		raise AssertionError(f'Demo did not reach its end: {recorder.captures}')
	# Keep the real application's Qt teardown behavior in the disposable process.
	sys.stdout.flush()
	sys.stderr.flush()
	os._exit(code)


if __name__ == '__main__':
	_record_isolated_demo(Path(sys.argv[1]))
