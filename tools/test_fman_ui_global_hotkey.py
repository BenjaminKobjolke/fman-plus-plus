"""Tests for the global hotkey check without native keyboard input."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import main

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from global_hotkey_check import shutdown_problem
from global_hotkey_fake_world import (
	FMAN_HWND, FakeWorld, FakeWorldTestCase, USER_HWND,
)
from global_hotkey_models import (
	FIXTURE_CHORDS, IN_USE_MESSAGE, Outcome, ProcessIdentity, Reason,
	RegistrationProbe, SETTING, SET_MESSAGE, SHORTCUT_DIALOG,
	ShutdownObservation,
)


class GlobalHotkeyCheckTest(FakeWorldTestCase):
	def test_passes_with_complete_evidence_and_leaves_nothing_behind(self):
		result = self.world.run()
		self.assertEqual(Outcome.PASSED, result.status, result.detail)
		chord = FIXTURE_CHORDS[0].name
		self.assertEqual(
			(IN_USE_MESSAGE % chord, None),
			(result.conflict.message, result.conflict.saved_chord))
		self.assertEqual((SET_MESSAGE % chord, chord),
			(result.setup.message, result.setup.saved_chord))
		self.assertGreater(result.setup.message_id, result.conflict.message_id)
		for evidence in (result.before_restart, result.after_restart):
			self.assertTrue(evidence.background.minimized)
			self.assertTrue(evidence.activated.foreground)
			self.assertFalse(evidence.activated.minimized)
			self.assertTrue(evidence.minimized.minimized)
		self.assertNotEqual(result.original_process, result.new_process)
		self.assertEqual(1.5, result.shutdown.elapsed_seconds)
		self.assertTrue(result.release_probe.acquired)
		self.assertTrue(result.restart.other_settings_kept)
		self.assertTrue(result.cleanup.shortcut_removed)
		self.assertTrue(result.cleanup.chord_released)
		self.assertEqual({'kept': True}, self.world.read_settings())
		self.assertEqual(4, self.world.presses)
		self.assertEqual(['acquired', 'released'], self.world.lock_events)
		self.assertEqual([], self.world.killed)
		self.assertEqual(USER_HWND, self.world.foreground)
		self.assertLessEqual(max(self.world.timeouts), 5)
		self.assertGreater(min(self.world.timeouts), 0)
		self.assertEqual('passed', json.loads(
			json.dumps(result.to_dict()))['status'])

	def test_uses_the_next_fixture_chord_when_one_is_taken(self):
		self.world.taken_chords = {FIXTURE_CHORDS[0].name}
		result = self.world.run()
		self.assertEqual((Outcome.PASSED, FIXTURE_CHORDS[1].name),
			(result.status, result.chord))

	def test_acknowledgement_without_a_new_message_is_not_enough(self):
		self.world.answers_dialog = False
		result = self._assert_stops(Outcome.INCONCLUSIVE, Reason.NOT_OBSERVED)
		self.assertIsNone(result.conflict)
		self.assertEqual(0, self.world.presses)
		self.assertEqual([(11, 2.0)], self.world.killed)
		self.assertTrue(result.cleanup.fman_terminated)

	def test_fails_when_fman_accepts_a_used_shortcut(self):
		self.world.ignores_conflict = True
		result = self._assert_stops(Outcome.FAILED, Reason.CONFLICT_ACCEPTED)
		self.assertTrue(result.cleanup.shortcut_removed)
		self.assertNotIn(SETTING, self.world.read_settings())

	def test_losing_the_registration_race_sends_no_input(self):
		release = self.world.release
		def lose_race():
			self.world.taken_chords = {FIXTURE_CHORDS[0].name}
			return release()
		self.world.release = lose_race
		self._assert_stops(Outcome.INCONCLUSIVE, Reason.CHORD_TAKEN)
		self.assertEqual(0, self.world.presses)

	def test_refused_release_stops_before_setting_the_shortcut(self):
		release = self.world.release
		self.world.release = lambda: not release()
		result = self._assert_stops(
			Outcome.INCONCLUSIVE, Reason.CHORD_NOT_RELEASED)
		self.assertIsNone(result.setup)
		self.assertTrue(result.cleanup.shortcut_removed)

	def test_denied_foreground_sends_no_input(self):
		self.world.receiver_allowed = False
		result = self._assert_stops(
			Outcome.INCONCLUSIVE, Reason.FOREGROUND_DENIED)
		self.assertEqual(0, self.world.presses)
		self.assertTrue(result.cleanup.shortcut_removed)
		self.assertFalse(self.world.minimized)

	def test_undelivered_input_fails(self):
		self.world.delivers_input = False
		result = self._assert_stops(Outcome.FAILED, Reason.NOT_ACTIVATED)
		self.assertIsNone(result.before_restart.activated)
		self.assertIsNone(result.shutdown)

	def test_another_window_in_front_is_inconclusive(self):
		def steal_foreground(_chord):
			self.world.foreground = USER_HWND
		self.world.send_chord = steal_foreground
		self._assert_stops(Outcome.INCONCLUSIVE, Reason.FOREGROUND_LOST)

	def test_window_that_stays_in_front_fails(self):
		send = self.world.send_chord
		def only_activate(chord):
			if self.world.foreground != FMAN_HWND:
				send(chord)
		self.world.send_chord = only_activate
		self._assert_stops(Outcome.FAILED, Reason.NOT_MINIMIZED)

	def test_hotkey_that_stops_working_after_the_restart_fails(self):
		self.world.hotkey_after_restart = False
		result = self._assert_stops(Outcome.FAILED, Reason.NOT_ACTIVATED)
		self.assertIsNotNone(result.before_restart.minimized)
		self.assertIsNone(result.after_restart.activated)

	def test_bad_shutdown_fails_but_still_gathers_restart_evidence(self):
		for shutdown, outcome, reason in (
				({'forced': True, 'exit_code': 15}, Outcome.FAILED,
					Reason.QUIT_FORCED),
				({'exit_code': 3, 'forced': False}, Outcome.FAILED,
					Reason.QUIT_EXIT_CODE),
				({'exit_code': None, 'forced': False}, Outcome.INCONCLUSIVE,
					Reason.EXIT_CODE_UNKNOWN)):
			with self.subTest(reason=reason), TemporaryDirectory() as temporary:
				self.world = FakeWorld(Path(temporary).resolve())
				self.world.shutdown = shutdown
				result = self._assert_stops(outcome, reason)
				self.assertIsNotNone(result.after_restart.minimized)

	def test_chord_still_in_use_after_quit_is_inconclusive(self):
		def probe(_chord):
			if self.world.running is None:
				return RegistrationProbe(False, False)
			return RegistrationProbe(True, True)
		self.world.probe = probe
		result = self._assert_stops(
			Outcome.INCONCLUSIVE, Reason.CHORD_NOT_RELEASED)
		self.assertIsNotNone(result.after_restart.minimized)

	def test_lost_or_changed_settings_after_the_restart_fail(self):
		for settings, reason in (
				({'kept': True}, Reason.SETTING_NOT_SAVED),
				({SETTING: FIXTURE_CHORDS[0].name}, Reason.SETTINGS_CHANGED)):
			with self.subTest(reason=reason), TemporaryDirectory() as temporary:
				self.world = FakeWorld(Path(temporary).resolve())
				self.world.on_restart = \
					lambda: self.world.write_settings(settings)
				self._assert_stops(Outcome.FAILED, reason)

	def test_startup_dialog_is_reported(self):
		dialog = {'type': 'MessageBox', 'text': 'Updated'}
		self.world.on_restart = lambda: self.world.session.update(
			startup_prompts={'dialog': dialog})
		result = self._assert_stops(Outcome.INCONCLUSIVE, Reason.DIALOG_OPEN)
		self.assertEqual(dialog, result.restart.startup_dialog)

	def test_failed_start_is_a_failure_and_cleanup_problem_is_reported(self):
		def fail():
			self.world.running = None
			raise RuntimeError('fman did not start')
		self.world.on_restart = fail
		result = self._assert_stops(Outcome.FAILED, Reason.RESTART_FAILED)
		self.assertFalse(result.cleanup.shortcut_removed)
		self.assertTrue(result.cleanup.errors)
		self.assertEqual([], self.world.killed)

	def test_unremovable_shortcut_terminates_only_the_owned_fman(self):
		self.world.removes_shortcut = False
		result = self._assert_stops(Outcome.INCONCLUSIVE, Reason.CLEANUP_FAILED)
		self.assertEqual([(21, 3.0)], self.world.killed)
		self.assertTrue(result.cleanup.fman_terminated)
		self.assertTrue(result.cleanup.chord_released)

	def test_cleanup_survives_a_key_typed_into_the_dialog(self):
		api = self.world.api
		commands = []
		def typed_key_answers(session, method, path, payload=None, *, timeout):
			if path != '/v1/command':
				return api(session, method, path, payload, timeout=timeout)
			commands.append(path)
			if len(commands) != 3:
				return api(session, method, path, payload, timeout=timeout)
			self.world.dialog = {'type': SHORTCUT_DIALOG}
			self.world._answer_dialog('Ctrl+Alt+Shift+T')
			return {'ok': True}
		self.world.api = typed_key_answers
		self.world.receiver_allowed = False
		result = self._assert_stops(
			Outcome.INCONCLUSIVE, Reason.FOREGROUND_DENIED)
		self.assertTrue(result.cleanup.shortcut_removed)
		self.assertIn('Something else', result.cleanup.errors[0])
		self.assertNotIn(SETTING, self.world.read_settings())
		self.assertEqual([], self.world.killed)

	def test_unexpected_native_error_keeps_evidence_and_cleans_up(self):
		def broken(_chord):
			raise OSError('native failure')
		self.world.send_chord = broken
		result = self._assert_stops(Outcome.INCONCLUSIVE, Reason.DRIVER_ERROR)
		self.assertIn('native failure', result.detail)
		self.assertTrue(result.cleanup.shortcut_removed)

	def test_interrupt_still_removes_the_shortcut(self):
		def interrupt(_chord):
			raise KeyboardInterrupt
		self.world.send_chord = interrupt
		with self.assertRaises(KeyboardInterrupt):
			self.world.run()
		self.assertNotIn(SETTING, self.world.read_settings())
		self.assertEqual(['acquired', 'released'], self.world.lock_events)

	def test_shutdown_needs_a_clean_unforced_exit(self):
		process = ProcessIdentity(1, 1.0)
		self.assertIsNone(shutdown_problem(
			ShutdownObservation(process, 1, 0, 'connection reset', False)))
		self.assertEqual(Reason.QUIT_FORCED, shutdown_problem(
			ShutdownObservation(process, 15, 0, None, True)).reason)


if __name__ == '__main__':
	main()
