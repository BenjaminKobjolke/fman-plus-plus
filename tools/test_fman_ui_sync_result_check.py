"""Exercise the combined check through the CLI against a simulated fman."""

from contextlib import redirect_stdout
from dataclasses import asdict, replace
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

import fman_ui
from fman_impl_loader import load_driver_sync_names
from sync_fixture import read_confirmed_state


_names = load_driver_sync_names()
_SESSION = '1' * 32
_START = '2' * 32
_HOLD = '3' * 32
_PID = 1234
_TEXT = 'Settings sync: already up to date'
_PLUGIN_TEXT = 'Plugins are up to date'
_START_TEXT = 'Syncing settings...'
_TITLE = 'fman'


class SyncResultCheckTest(TestCase):
	def setUp(self) -> None:
		temp = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.enterContext(patch.dict(os.environ, {'TEMP': str(temp)}))
		self.fman = _Fman(temp)
		self.enterContext(patch(
			'fman_ui._read_current', return_value=self.fman.session))
		self.enterContext(patch('fman_ui._api', self.fman.api))

	def test_release_and_sample_before_separate_cli_would_miss_result(self) -> None:
		code, result = self._check()
		self.assertEqual(0, code, result)
		self.assertEqual('passed', result['status'])
		self.assertEqual(_START, result['identity']['start_id'])
		self.assertEqual(_SESSION, result['identity']['session_id'])
		self.assertEqual(_PID, result['identity']['pid'])
		self.assertEqual(5, result['identity']['invocation'])
		self.assertEqual(11, result['timing']['message_id'])
		points = result['timing']['checkpoints']
		self.assertEqual([1500, 4200, 5600], [p['requested_ms'] for p in points])
		self.assertEqual([True, True, False], [p['visible'] for p in points])
		self.assertTrue(all(not p['missed'] for p in points))
		self.assertTrue(result['command_ended'])
		self.assertIsNone(self.fman.control.hold)
		code, separate = self._cli(
			'status-check', '--contains', _TEXT, '--after-id', '10', '--wait', '0')
		self.assertEqual(0, code)
		self.assertFalse(separate['found'])

	def test_ignores_an_already_visible_identical_message(self) -> None:
		self.fman.baseline_text = _TEXT
		self.fman.publish_result = False
		code, result = self._check('--wait', '200')
		self.assertEqual(1, code)
		self.assertEqual('inconclusive', result['status'])
		self.assertFalse(result['timing']['found'])
		self.assertIsNone(self.fman.control.hold)

	def test_identical_replacement_cannot_prove_expiry(self) -> None:
		self.fman.replacement = True
		code, result = self._check()
		self.assertEqual(1, code)
		self.assertEqual('inconclusive', result['status'])
		last = result['timing']['checkpoints'][-1]
		self.assertEqual(12, last['snapshot']['message_id'])

	def test_late_samples_cannot_prove_visibility(self) -> None:
		self.fman.status_lag = .3
		code, result = self._check()
		self.assertEqual(1, code)
		self.assertEqual('inconclusive', result['status'])
		self.assertGreater(result['timing']['checkpoints'][0]['late_by_ms'], 250)

	def test_brief_connection_reset_recovers_within_the_sample_window(self) -> None:
		read = self.fman.api
		resets = 0

		def reset_once(session, method, path, *, timeout):
			nonlocal resets
			if path == '/v1/status' and self.fman.now >= 4.2 and not resets:
				resets += 1
				raise ConnectionResetError(10054, 'simulated connection reset')
			return read(session, method, path, timeout=timeout)

		with patch('fman_ui._api', reset_once):
			code, result = self._check()
		self.assertEqual(1, resets)
		self.assertEqual(0, code, result)
		self.assertTrue(all(not p['missed'] for p in result['timing']['checkpoints']))

	def test_dialog_stays_open_while_the_plugin_command_waits(self) -> None:
		self.fman.expect_dialog = True
		self.fman.arm('plugins')
		code, result = self._check(target='plugins', expect='dialog')
		self.assertEqual(0, code, result)
		self.assertEqual('passed', result['status'])
		self.assertEqual(_PLUGIN_TEXT, result['dialog']['text'])
		self.assertEqual(10, result['dialog_status']['message_id'])
		self.assertFalse(result['dialog_status']['active'])
		self.assertFalse(result['command_ended'])
		self.assertTrue(self.fman.dialog_open)

	def test_dialog_with_uncleared_status_fails(self) -> None:
		self.fman.expect_dialog = True
		self.fman.clear_status = False
		code, result = self._check(expect='dialog')
		self.assertEqual(1, code)
		self.assertEqual('failed', result['status'])
		self.assertTrue(result['dialog_status']['active'])
		self.assertTrue(self.fman.dialog_open)

	def test_old_dialog_history_cannot_prove_a_dialog_opened(self) -> None:
		self.fman.publish_result = False
		code, result = self._check('--wait', '200', expect='dialog')
		self.assertEqual(1, code)
		self.assertEqual('inconclusive', result['status'])
		self.assertIsNone(result['dialog'])

	def test_wrong_hold_or_target_does_not_release(self) -> None:
		for hold_id, target in (('4' * 32, 'settings'), (_HOLD, 'plugins')):
			with self.subTest(hold_id=hold_id, target=target):
				code, result = self._check(hold_id=hold_id, target=target)
				self.assertEqual(1, code)
				self.assertEqual('inconclusive', result['status'])
				self.assertEqual(_HOLD, self.fman.control.hold.request_id)

	def test_unreadable_baseline_releases_the_accepted_hold(self) -> None:
		self.fman.baseline_unreadable = True
		code, result = self._check()
		self.assertEqual(1, code)
		self.assertEqual('inconclusive', result['status'])
		self.assertIsNone(self.fman.control.hold)

	def test_restarted_process_cannot_supply_evidence(self) -> None:
		self.fman.restart_on_release = True
		code, result = self._check()
		self.assertEqual(1, code)
		self.assertEqual('inconclusive', result['status'])
		self.assertEqual(_START, result['identity']['start_id'])

	def test_missing_session_has_a_typed_cli_verdict(self) -> None:
		with patch('fman_ui._read_current', side_effect=FileNotFoundError):
			code, result = self._check()
		self.assertEqual(1, code)
		self.assertEqual('inconclusive', result['status'])
		self.assertEqual(_SESSION, result['identity']['session_id'])
		self.assertIsNone(result['identity']['start_id'])
		self.assertEqual(_HOLD, self.fman.control.hold.request_id)

	def test_brief_fixture_sharing_denial_recovers_during_observation(self) -> None:
		reads_denied = 0

		def read_state(session):
			nonlocal reads_denied
			if self.fman.released_at is not None and not reads_denied:
				reads_denied += 1
				error = PermissionError('sharing violation')
				error.winerror = 32
				raise error
			return read_confirmed_state(session)

		with patch('sync_result_evidence.read_confirmed_state', side_effect=read_state):
			code, result = self._check()
		self.assertEqual(1, reads_denied)
		self.assertEqual(0, code, result)

	def _check(
		self, *extra: str, target: str = 'settings', expect: str = 'status',
		hold_id: str = _HOLD,
	) -> tuple[int, dict]:
		with patch('sync_result_check.monotonic', self.fman.monotonic), \
			patch('sync_result_check.sleep', self.fman.sleep):
			return self._cli(
				'sync-result-check', '--hold-id', hold_id, '--target', target,
				'--expect', expect, '--contains',
				_PLUGIN_TEXT if target == 'plugins' else _TEXT, *extra)

	def _cli(self, *args: str) -> tuple[int, dict]:
		output = StringIO()
		with redirect_stdout(output):
			exit_code = fman_ui.main([*args, '--session', _SESSION])
		return exit_code, json.loads(output.getvalue())


class _Fman:
	"""Publish the same file and local HTTP evidence as a held fman worker."""

	def __init__(self, temp: Path) -> None:
		profile = temp / 'fman-ui' / _SESSION / 'profile'
		self.session = {
			'session_id': _SESSION, 'fman_pid': _PID, 'profile': str(profile),
			'sync_fixture': True, 'sync_fixture_start_id': _START,
		}
		self._state_path = profile / _names.SYNC_DIRECTORY / _names.SYNC_STATE_FILE
		self._control_path = self._state_path.with_name(_names.SYNC_CONTROL_FILE)
		self._state_path.parent.mkdir(parents=True)
		self.now = 0.0
		self.released_at = None
		self.baseline_text = _START_TEXT
		self.expect_dialog = False
		self.publish_result = True
		self.replacement = False
		self.clear_status = True
		self.baseline_unreadable = False
		self.restart_on_release = False
		self.status_lag = 0.0
		self.arm('settings')

	@property
	def control(self):
		return _names.SyncControl.read(self._control_path, _START)

	@property
	def dialog_open(self) -> bool:
		return self.expect_dialog and self._result_shown

	def arm(self, target: str) -> None:
		hold = _names.SyncHoldRequest(_HOLD, _names.SyncRequest(target))
		self._control_path.write_text(
			json.dumps(asdict(_names.SyncControl(_START, hold=hold))), encoding='utf-8')
		self.command = 'Sync' + target.capitalize()
		self.result_text = _PLUGIN_TEXT if target == 'plugins' else _TEXT
		self._publish_state()

	def monotonic(self) -> float:
		return self.now

	def sleep(self, seconds: float) -> None:
		self._observe_release()
		self.now += seconds
		self._publish_state()

	def api(self, session, method, path, *, timeout=None) -> dict:
		assert session is self.session and method == 'GET'
		self._observe_release()
		if path == '/v1/dialog':
			dialog = {'type': 'MessageBox', 'title': _TITLE, 'text': self.result_text}
			return {'dialog': dialog if self.dialog_open else None}
		assert path == '/v1/status'
		if self.baseline_unreadable and self.released_at is None:
			raise TimeoutError
		if self._result_shown and not self.expect_dialog:
			self.sleep(self.status_lag)
			shown = self.released_at + .1
			message_id = 12 if self.replacement and self.now >= shown + 5.3 else 11
			return self._status(
				message_id, self.result_text, shown, self.now < shown + 5)
		active = not (self.dialog_open and self.clear_status)
		return self._status(10, self.baseline_text, 0, active)

	@property
	def _result_shown(self) -> bool:
		return (self.publish_result and self.released_at is not None
			and round(self.now - self.released_at, 6) >= .1)

	def _observe_release(self) -> None:
		if self.released_at is None and self.control.hold is None:
			self.released_at = self.now
			self._publish_state()

	def _publish_state(self) -> None:
		released = self.released_at is not None
		start = '9' * 32 if released and self.restart_on_release else _START
		hold = _names.SyncHoldPhase.RELEASED if released else _names.SyncHoldPhase.HELD
		state = _names.SyncRuntimeState(
			_SESSION, start, _PID, startup=_names.SyncStartup(1, [], True, 0),
			hold=hold, hold_id=_HOLD,
			dialogs=[_names.SyncDialog(_TITLE, self.result_text, '', '')],
			commands=[_names.SyncCommandEvent(self.command, 'start', 5, 5)],
		)
		if self.dialog_open:
			state.dialogs.append(state.dialogs[0])
		if self._result_shown and not self.expect_dialog:
			state.commands.append(replace(
				state.commands[0], phase='end', sequence=6))
		self._state_path.write_text(json.dumps(asdict(state)), encoding='utf-8')

	def _status(self, message_id: int, text: str, shown: float, active: bool) -> dict:
		return {
			'message_id': message_id, 'message_text': text,
			'current_text': text if active else 'Ready.',
			'shown_at_ms': round(shown * 1000), 'sampled_at_ms': round(self.now * 1000),
			'active': active, 'visible': active,
		}
