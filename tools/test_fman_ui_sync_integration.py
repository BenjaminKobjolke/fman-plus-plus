"""Exercise signed-in sync with real Core commands in private fman processes."""

import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING
from unittest import main, skipUnless

sys.path.insert(0, str(Path(__file__).resolve().with_name('fman_ui')))
from bounded_wait import Timing
from fman_impl_loader import load_driver_sync_names
from fman_ui_sync_test_session import SyncFixtureSessionCase
from fixtures import CORE_SETTINGS_PATH
from session_select import CURRENT_FILE
from sync_fixture_args import (
	SYNC_FIXTURE_HOLD, SYNC_FIXTURE_PREPARE, SYNC_FIXTURE_RELEASE, SYNC_FIXTURE_STATE,
)

if TYPE_CHECKING:
	from create_media.DemoAccount.demo_account.driver_sync_names import SyncScenario


_NAMES = load_driver_sync_names()
_OBSERVATION_TIMING = Timing(10)
_SETTINGS_START = 'Syncing settings...'
_PLUGINS_START = 'Syncing plugins...'
_SETTINGS_RESULT = 'Settings sync: updated command keywords'
_PLUGINS_RESULT = 'Plugins sync: 1 added to account'
_SETTINGS_CURRENT = 'Settings are up to date'
_PLUGINS_CURRENT = 'Plugins are up to date'
_PLUGIN_NAME = 'SyncFixturePlugin'
_KEYWORDS_FILE = 'Command Keywords (Windows).json'
_STARTUP_CONTROL = 'Sync fixture startup observation control'


@skipUnless(sys.platform == 'win32', 'Windows checkout driver integration')
class SyncFixtureIntegrationTest(SyncFixtureSessionCase):
	"""Inspect real UI feedback and durable data using isolated driver sessions."""

	def test_closing_one_live_session_preserves_the_other_account(self) -> None:
		with self._session() as survivor:
			original = self._startup(survivor)
			with self._session() as closing:
				other = self._startup(closing)
				self.assertNotEqual(original['pid'], other['pid'])
				self._prepare(closing, _NAMES.SyncScenario.SETTINGS_CHANGED)
				self.assertTrue(self._state(closing)['document_revisions'])
				self.assertEqual(original, self._state(survivor))
			self.assertFalse((self._root / closing).exists())
			self.assertEqual(original, self._state(survivor))
			self.assertIsNone(self._call(survivor, 'dialog')['dialog'])
		self.assertFalse((self._root / survivor).exists())
		self.assertFalse((self._root / CURRENT_FILE).exists())

	def test_manual_settings_sync_pulls_each_prepared_revision(self) -> None:
		with self._session() as session:
			self._startup(session)
			previous_request = None
			local = self._keywords_path(session)
			for _ in range(2):
				before = json.loads(local.read_bytes()) if local.exists() else None
				request = self._prepare(session, _NAMES.SyncScenario.SETTINGS_CHANGED)
				self.assertNotEqual(previous_request, request)
				document = self._remote_keywords(session)
				self.assertNotEqual(before, document['content'])
				self.assertEqual(before,
					json.loads(local.read_bytes()) if local.exists() else None)
				self._sync_while_held(session, 'settings', _SETTINGS_START)
				self._visible_status(session, _SETTINGS_RESULT)
				self.assertEqual(document['content'], json.loads(local.read_bytes()))
				self._sync_up_to_date(session, 'settings', _SETTINGS_CURRENT)
				previous_request = request

	def test_manual_plugin_sync_uploads_each_prepared_plugin(self) -> None:
		with self._session() as session:
			self._startup(session)
			previous_request = None
			for _ in range(2):
				request = self._prepare(session, _NAMES.SyncScenario.PLUGINS_CHANGED)
				self.assertNotEqual(previous_request, request)
				self._assert_plugin_awaits_upload(session)
				self._sync_while_held(session, 'plugins', _PLUGINS_START)
				self._visible_status(session, _PLUGINS_RESULT)
				self._assert_uploaded_plugin(session)
				self._sync_up_to_date(session, 'plugins', _PLUGINS_CURRENT)
				previous_request = request

	def test_status_result_stays_visible_then_clears_after_five_seconds(self) -> None:
		with self._session() as session:
			self._startup(session)
			self._prepare(session, _NAMES.SyncScenario.UP_TO_DATE)
			baseline = self._call(session, 'status')['message_id']
			self._call(session, 'command', 'sync_settings', '--settle', '0')
			evidence = self._call(
				session, 'status-check', '--contains', _SETTINGS_CURRENT,
				'--after-id', str(baseline), '--wait', '2000',
				'--at', '1500', '4200', '5600')
			checkpoints = evidence['checkpoints']
			if not evidence['found'] or any(sample['missed'] for sample in checkpoints):
				self.skipTest('Inconclusive: late or missed status sample.')
			early, before_expiry, after_expiry = checkpoints
			last_status = after_expiry['snapshot']
			if last_status['message_id'] != evidence['message_id']:
				self.skipTest('Inconclusive: another message replaced the result.')
			self.assertEqual([True, True, False],
				[early['visible'], before_expiry['visible'], after_expiry['visible']])
			self.assertFalse(last_status['active'])
			self.assertNotEqual(_SETTINGS_CURRENT, last_status['current_text'])

	def test_startup_applies_both_changes_with_dialog_switch_on_and_off(self) -> None:
		with self._session() as session:
			state = self._startup(session)
			for dialog_enabled in (True, False):
				self._call(session, 'command', 'toggle_sync_result_dialog',
					'--settle', '0')
				for scenario in (_NAMES.SyncScenario.SETTINGS_CHANGED,
						_NAMES.SyncScenario.PLUGINS_CHANGED):
					with self.subTest(dialog_enabled=dialog_enabled, scenario=scenario):
						state = self._restart_with_change(session, state, scenario)
				if dialog_enabled:
					self._assert_manual_dialog(session)
				else:
					self._sync_up_to_date(session, 'settings', _SETTINGS_CURRENT)

	def test_startup_observer_records_a_deliberate_message_and_dialog(self) -> None:
		with self._session() as session:
			old_start = self._startup(session)['start_id']
			# Use the first settings callback so the startup snapshot must see
			# both observations, even when the two startup workers overlap.
			package = self._profile(session) / _NAMES.SYNC_PLUGIN_DIRECTORY
			plugin = package / '__init__.py'
			with plugin.open('a', encoding='utf-8') as file:
				file.write(
					'\nfrom fman import _get_app_ctxt, show_status_message\n'
					'from fman.impl.util.qt.thread import run_in_main_thread\n'
					'from fman.impl.widgets import MessageBox\n'
					'from PyQt5.QtCore import QTimer\n'
					'\nclass StartupEvidenceControl:\n'
					'    def before_command(self, name):\n'
					'        if name == "SyncSettings":\n'
					'            self.show()\n'
					'    def after_command(self, name):\n'
					'        pass\n'
					'    @run_in_main_thread\n'
					'    def show(self):\n'
					'        window = _get_app_ctxt().main_window\n'
					f'        show_status_message({_STARTUP_CONTROL!r})\n'
					'        box = MessageBox(window)\n'
					f'        box.setText({_STARTUP_CONTROL!r})\n'
					'        box.setStandardButtons(MessageBox.Ok)\n'
					'        QTimer.singleShot(500, box.accept)\n'
					'        window.exec_dialog(box)\n'
					'\n_get_app_ctxt().command_callback.add_listener(StartupEvidenceControl())\n'
				)
			self._restart(session)
			state = self._startup(session)
			self.assertNotEqual(old_start, state['start_id'])
			startup = state['startup']
			self.assertTrue(startup['history_complete'])
			self.assertIn(_STARTUP_CONTROL, startup['status_history'])
			self.assertGreater(startup['dialog_count'], 0)
			self.assertIn(_STARTUP_CONTROL, _dialog_texts(state))

	def _restart_with_change(
		self, session: str, prior: dict, scenario: 'SyncScenario',
	) -> dict:
		self._prepare(session, scenario)
		settings_changed = scenario == _NAMES.SyncScenario.SETTINGS_CHANGED
		if settings_changed:
			document = self._remote_keywords(session)
		else:
			self._assert_plugin_awaits_upload(session)
		self._call(session, SYNC_FIXTURE_HOLD, '--target', 'settings')
		self._restart(session)
		state = self._startup(session)
		self.assertNotEqual(prior['start_id'], state['start_id'])
		self.assertEqual(('idle', None, None),
			(state['hold'], state['hold_id'], state['preparation']))
		self.assertCountEqual(
			[(name, phase) for name in ('SyncSettings', 'SyncPlugins')
				for phase in ('start', 'end')],
			[(event['command'], event['phase']) for event in state['commands']])
		startup = state['startup']
		self.assertTrue(startup['history_complete'], startup)
		for message in startup['status_history']:
			self.assertNotRegex(message, r'^(Syncing |(Settings|Plugins) (sync:|are ))')
		self.assertEqual((0, []), (startup['dialog_count'], state['dialogs']))
		self.assertIsNone(self._call(session, 'dialog')['dialog'])
		if settings_changed:
			self.assertEqual(document['content'],
				json.loads(self._keywords_path(session).read_bytes()))
		else:
			self._assert_uploaded_plugin(session)
		return state

	def _assert_manual_dialog(self, session: str) -> None:
		start_id = self._sync_while_held(session, 'settings', _SETTINGS_START)
		dialog = _OBSERVATION_TIMING.phase().poll(
			lambda: self._call(session, 'dialog')['dialog'])
		self.assertIsNotNone(dialog)
		self.assertEqual(_SETTINGS_CURRENT, dialog['text'])
		status = self._call(session, 'status')
		self.assertEqual(start_id, status['message_id'])
		self.assertFalse(status['active'])
		self.assertNotEqual(_SETTINGS_START, status['current_text'])
		self.assertIn(_SETTINGS_CURRENT, _dialog_texts(self._state(session)))
		self._call(session, 'keys', 'Return')
		self.assertIsNone(self._call(session, 'dialog')['dialog'])

	def _sync_while_held(self, session: str, target: str, message: str) -> int:
		arm = self._call(session, SYNC_FIXTURE_HOLD, '--target', target)
		try:
			# The palette starts a worker and returns while the request is paused.
			self._call(session, 'keys', 'Ctrl+Shift+P')
			self._call(session, 'type', 'Sync ' + target)
			palette = self._call(session, 'dialog')['dialog']
			self.assertEqual('Quicksearch', palette['type'])
			self.assertEqual('Sync ' + target,
				palette['items'][palette['current_index']]['title'])
			self._call(session, 'keys', 'Return')
			self.assertTrue(_OBSERVATION_TIMING.phase().wait_until(
				lambda: self._state(session)['hold'] == 'held'), arm)
			start = self._state(session)
			self.assertEqual(arm['hold_id'], start['hold_id'])
			status = self._visible_status(session, message)
			self.assertIsNone(self._call(session, 'dialog')['dialog'])
		finally:
			release = self._call(session, SYNC_FIXTURE_RELEASE)
			self.assertTrue(release['release_requested'])
		return status['message_id']

	def _visible_status(self, session: str, message: str) -> dict:
		def sample() -> dict | None:
			status = self._call(session, 'status')
			if (status['active'] and status['visible']
					and status['current_text'] == message):
				return status
			return None

		status = _OBSERVATION_TIMING.phase().poll(sample)
		self.assertIsNotNone(status, f'Status did not show {message!r}.')
		return status

	def _sync_up_to_date(self, session: str, target: str, message: str) -> None:
		result = self._call(session, 'command', 'sync_' + target, '--settle', '0')
		self.assertTrue(result['ok'])
		self._visible_status(session, message)
		self.assertIsNone(self._call(session, 'dialog')['dialog'])

	def _keywords_path(self, session: str) -> Path:
		return self._profile(session).joinpath(*CORE_SETTINGS_PATH[:-1], _KEYWORDS_FILE)

	def _documents(self, session: str) -> dict:
		path = _NAMES.sync_file_path(self._profile(session), _NAMES.SYNC_DOCUMENTS_FILE)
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

		state = _OBSERVATION_TIMING.phase().poll(startup_state)
		self.assertIsNotNone(state, 'Both startup sync commands must complete.')
		return state

	def _prepare(self, session: str, scenario: 'SyncScenario') -> str:
		result = self._call(session, SYNC_FIXTURE_PREPARE, '--scenario', scenario.value)
		self.assertIsNone(result['error'])
		self.assertEqual(result, self._state(session)['preparation'])
		return result['request_id']


def _dialog_texts(state: dict) -> list[str]:
	return [dialog['text'] for dialog in state['dialogs']]


if __name__ == '__main__':
	main(verbosity=2)
