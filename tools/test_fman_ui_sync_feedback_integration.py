"""Verify settings and plugin result evidence in real signed-in fman sessions."""

from contextlib import AbstractContextManager
import json
from pathlib import Path
import sys
from unittest import main, skipUnless

sys.path.insert(0, str(Path(__file__).resolve().with_name('fman_ui')))
from fman_ui_sync_test_session import (
	SYNC_DIALOG_SETTING, SYNC_NAMES, SYNC_OBSERVATION_TIMING, SyncFixtureSessionCase,
	result_check_args,
)
from global_hotkey_models import Outcome
from status_check import LATENESS_ALLOWANCE_MS
from sync_result_check_args import ResultMode, SYNC_STATUS_OFFSETS_MS


@skipUnless(sys.platform == 'win32', 'Windows checkout driver integration')
class SyncFixtureFeedbackIntegrationTest(SyncFixtureSessionCase):

	def test_settings_changed_and_current_status(self) -> None:
		self._exercise_settings(ResultMode.STATUS, changes=2)

	def test_plugins_changed_and_current_status(self) -> None:
		self._exercise_plugins(ResultMode.STATUS, changes=2)

	def test_settings_changed_and_current_dialogs(self) -> None:
		self._exercise_settings(ResultMode.DIALOG)

	def test_plugins_changed_and_current_dialogs(self) -> None:
		self._exercise_plugins(ResultMode.DIALOG)

	def _exercise_settings(self, mode: ResultMode, *, changes: int = 1) -> None:
		with self._feedback_session(mode) as session:
			self._startup(session)
			local = self._keywords_path(session)
			previous_request = None
			for _ in range(changes):
				before = local.read_bytes() if local.exists() else None
				request = self._prepare(
					session, SYNC_NAMES.SyncScenario.SETTINGS_CHANGED)
				self.assertNotEqual(previous_request, request)
				document = self._remote_keywords(session)
				self.assertNotEqual(
					json.loads(before) if before else None, document['content'])
				self.assertEqual(before, local.read_bytes() if local.exists() else None)
				self._check_result(session, 'settings', mode,
					'Settings sync: updated command keywords')
				self.assertEqual(document['content'], json.loads(local.read_bytes()))
				previous_request = request
			self._prepare(session, SYNC_NAMES.SyncScenario.UP_TO_DATE)
			before = local.read_bytes()
			self._check_result(session, 'settings', mode, 'Settings are up to date')
			self.assertEqual(before, local.read_bytes())

	def _exercise_plugins(self, mode: ResultMode, *, changes: int = 1) -> None:
		with self._feedback_session(mode) as session:
			self._startup(session)
			previous_request = None
			for _ in range(changes):
				request = self._prepare(
					session, SYNC_NAMES.SyncScenario.PLUGINS_CHANGED)
				self.assertNotEqual(previous_request, request)
				self._assert_plugin_awaits_upload(session)
				self._check_result(session, 'plugins', mode,
					'Plugins sync: 1 added to account')
				self._assert_uploaded_plugin(session)
				previous_request = request
			self._prepare(session, SYNC_NAMES.SyncScenario.UP_TO_DATE)
			before = self._documents(session)['plugins']
			self._check_result(session, 'plugins', mode, 'Plugins are up to date')
			self.assertEqual(before, self._documents(session)['plugins'])

	def _feedback_session(self, mode: ResultMode) -> AbstractContextManager[str]:
		settings = json.dumps({SYNC_DIALOG_SETTING: mode is ResultMode.DIALOG})
		return self._session('--core-settings', settings)

	def _check_result(
		self, session: str, target: str, mode: ResultMode, text: str,
	) -> None:
		held = self._start_held_sync(session, target)
		result = self._call(session, *result_check_args(held, target, mode, text))
		self.assertEqual(Outcome.PASSED, result['status'], result)
		command = 'Sync' + target.capitalize()
		start = held['commands'][-1]
		self.assertEqual((command, 'start'), (start['command'], start['phase']))
		self.assertEqual({
			'session_id': session, 'start_id': held['start_id'], 'pid': held['pid'],
			'hold_id': held['hold_id'], 'invocation': start['invocation'],
		}, result['identity'])
		self.assertEqual(start['sequence'], result['command_sequence_before_release'])
		if mode is ResultMode.DIALOG:
			self._inspect_and_dismiss_dialog(session, result, text)
		else:
			self._assert_status_timing(session, result, text)
		self.assertTrue(SYNC_OBSERVATION_TIMING.phase().wait_until(
			lambda: any(event['phase'] == 'end' and event['command'] == command
				and event['invocation'] == start['invocation']
				and event['sequence'] > start['sequence']
				for event in self._state(session)['commands'])), result)

	def _inspect_and_dismiss_dialog(
		self, session: str, result: dict, text: str,
	) -> None:
		self.assertFalse(result['command_ended'], result)
		self.assertEqual(text, result['dialog']['text'])
		active = self._call(session, 'dialog')['dialog']
		self.assertIsNotNone(active, result)
		self.assertEqual(
			result['dialog'], {key: active[key] for key in result['dialog']})
		baseline, cleared = result['baseline'], result['dialog_status']
		self.assertTrue(baseline['active'], result)
		self.assertEqual(baseline['message_id'], cleared['message_id'])
		self.assertFalse(cleared['active'], result)
		self._call(session, 'keys', 'Return')
		self.assertIsNone(self._call(session, 'dialog')['dialog'])

	def _assert_status_timing(self, session: str, result: dict, text: str) -> None:
		self.assertTrue(result['command_ended'], result)
		timing = result['timing']
		self.assertTrue(timing['found'], result)
		self.assertEqual(text, timing['message_text'])
		self.assertGreater(timing['message_id'], result['baseline']['message_id'])
		samples = timing['checkpoints']
		self.assertEqual(
			SYNC_STATUS_OFFSETS_MS, tuple(s['requested_ms'] for s in samples))
		self.assertEqual([True, True, False], [s['visible'] for s in samples], timing)
		for sample in samples:
			self.assertFalse(sample['missed'], sample)
			self.assertLessEqual(sample['late_by_ms'], LATENESS_ALLOWANCE_MS, sample)
			self.assertEqual(timing['message_id'], sample['snapshot']['message_id'])
		self.assertFalse(samples[-1]['snapshot']['active'], samples[-1])
		self.assertIsNone(self._call(session, 'dialog')['dialog'])


if __name__ == '__main__':
	main(verbosity=2)
