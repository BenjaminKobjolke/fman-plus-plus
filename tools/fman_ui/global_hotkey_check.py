"""Check that fman's global hotkey works before and after a real restart."""

import os
from pathlib import Path
import sys

from bounded_wait import Timing
from global_hotkey_activation import ActivationCheck
from global_hotkey_models import (
	ActivationEvidence, CheckStop, Chord, CleanupEvidence, FIXTURE_CHORDS,
	HotkeyCheckResult, IN_USE_MESSAGE, Outcome, REMOVE_KEY, Reason,
	RestartEvidence, SET_MESSAGE, ShutdownObservation, failed, inconclusive,
)
from global_hotkey_session import HotkeySession, Lifecycle
from global_hotkey_windows import NativeDesktop
from session_reaper import SESSION_FILE

# A key typed by the user can close fman's shortcut dialog once by accident.
_REMOVAL_ATTEMPTS = 2


def run_global_hotkey_check(session: dict, lifecycle: Lifecycle,
		native: NativeDesktop, timing: Timing) -> HotkeyCheckResult:
	return _GlobalHotkeyCheck(session, lifecycle, native, timing).run()


def run_global_hotkey_command(session: dict, lifecycle: Lifecycle,
		wait_seconds: float) -> dict:
	"""Run the check on the real desktop for the driver's command line."""
	if sys.platform != 'win32':
		raise ValueError('global-hotkey-check is supported on Windows only.')
	# Counts as use, so the idle reaper leaves the session alone.
	os.utime(Path(session['profile']).parent / SESSION_FILE, None)
	native = NativeDesktop()
	return run_global_hotkey_check(session, lifecycle, native,
		Timing(wait_seconds, sleep=native.sleep)).to_dict()


def _driver_error(error: Exception) -> CheckStop:
	return inconclusive(Reason.DRIVER_ERROR,
		'%s: %s' % (type(error).__name__, error))


def shutdown_problem(shutdown: ShutdownObservation) -> CheckStop | None:
	if shutdown.forced:
		return failed(Reason.QUIT_FORCED,
			'fman did not quit by itself and was stopped.')
	if shutdown.exit_code is None:
		return inconclusive(Reason.EXIT_CODE_UNKNOWN,
			'The exit code of fman could not be read.')
	if shutdown.exit_code != 0:
		return failed(Reason.QUIT_EXIT_CODE,
			'fman quit with exit code %d.' % shutdown.exit_code)
	return None


class _GlobalHotkeyCheck:
	def __init__(self, session: dict, lifecycle: Lifecycle,
			native: NativeDesktop, timing: Timing) -> None:
		self._session = session
		self._lifecycle = lifecycle
		self._native = native
		self._fman = HotkeySession(session, lifecycle, timing)
		self._activation = ActivationCheck(self._fman, native, timing)
		self._result = HotkeyCheckResult(
			session['session_id'], session.get('build'))
		self._stops: list[CheckStop] = []
		self._chord: Chord | None = None

	def run(self) -> HotkeyCheckResult:
		try:
			with self._native.lock:
				self._run_locked()
		except CheckStop as stop:
			self._stops.append(stop)
		except Exception as error:
			self._stops.append(_driver_error(error))
		self._conclude()
		return self._result

	def _run_locked(self) -> None:
		original_foreground = self._native.windows.foreground_window()
		try:
			self._check()
		except CheckStop as stop:
			self._stops.append(stop)
		except Exception as error:
			self._stops.append(_driver_error(error))
		finally:
			# Also reached on Ctrl+C, which must not leave the chord behind.
			try:
				self._native.reservation.release()
				if self._chord is not None:
					self._remove_shortcut(self._chord)
			finally:
				hwnd = (self._session.get('window') or {}).get('hwnd', 0)
				self._native.windows.restore_foreground(
					original_foreground, (hwnd,))

	def _conclude(self) -> None:
		"""A real fman failure outranks whatever could not be observed."""
		if not self._stops:
			self._result.status = Outcome.PASSED
			return
		self._result.record_stop(next(
			(stop for stop in self._stops if stop.outcome is Outcome.FAILED),
			self._stops[0]))

	def _check(self) -> None:
		self._prepare()
		chord = self._reserve_chord()
		self._show_conflict(chord)
		if not self._native.reservation.release():
			raise inconclusive(Reason.CHORD_NOT_RELEASED,
				'Windows did not release the shortcut this check held.')
		self._set_shortcut(chord)
		self._result.before_restart = ActivationEvidence()
		self._activation.run(chord, self._result.before_restart)
		self._restart(chord)
		self._result.after_restart = ActivationEvidence()
		self._activation.run(chord, self._result.after_restart)

	def _prepare(self) -> None:
		self._fman.require_disposable()
		target = self._fman.target()
		self._result.original_process = target.process
		self._activation.observe(target)
		self._activation.require_safe_input()
		if self._fman.saved_chord() is not None:
			raise inconclusive(Reason.SHORTCUT_ALREADY_SET,
				'The session already has a global hotkey.')
		self._fman.require_idle()

	def _reserve_chord(self) -> Chord:
		for chord in FIXTURE_CHORDS:
			if self._native.reservation.reserve(chord):
				self._result.chord = chord.name
				return chord
		raise inconclusive(Reason.NO_FREE_CHORD,
			'Other programs use every test shortcut.')

	def _show_conflict(self, chord: Chord) -> None:
		self._chord = chord
		conflict = self._fman.record_shortcut(chord.name)
		self._result.conflict = conflict
		if conflict.message != IN_USE_MESSAGE % chord.name or \
				conflict.saved_chord is not None:
			raise failed(Reason.CONFLICT_ACCEPTED,
				'fman accepted a shortcut that was already in use.')

	def _set_shortcut(self, chord: Chord) -> None:
		setup = self._fman.record_shortcut(chord.name)
		self._result.setup = setup
		if setup.message != SET_MESSAGE % chord.name:
			raise inconclusive(Reason.CHORD_TAKEN,
				'Another program took the shortcut first.')
		if setup.saved_chord != chord.name:
			raise failed(Reason.SETTING_NOT_SAVED,
				'fman did not save the shortcut.')

	def _restart(self, chord: Chord) -> None:
		other_settings = self._fman.other_settings()
		def on_stopped(shutdown: ShutdownObservation) -> None:
			self._record_shutdown(shutdown, chord)
		try:
			self._lifecycle.restart(self._session, on_stopped)
		except Exception as error:
			if self._result.shutdown is None:
				raise
			raise failed(Reason.RESTART_FAILED, str(error)) from error
		target = self._fman.target()
		self._result.new_process = target.process
		if target.process == self._result.original_process:
			raise inconclusive(Reason.OWNERSHIP_LOST, 'fman was not replaced.')
		saved = self._fman.read_settings()
		evidence = RestartEvidence(
			(self._session.get('startup_prompts') or {}).get('dialog'),
			self._fman.last_message(), self._fman.saved_chord(),
			all(key in saved and saved[key] == value
				for key, value in other_settings.items()))
		self._result.restart = evidence
		self._judge_restart(evidence, chord)

	def _record_shutdown(self, shutdown: ShutdownObservation,
			chord: Chord) -> None:
		self._result.shutdown = shutdown
		problem = shutdown_problem(shutdown)
		if problem is not None:
			self._stops.append(problem)
		probe = self._native.reservation.probe(chord)
		self._result.release_probe = probe
		if not (probe.acquired and probe.released):
			self._stops.append(inconclusive(Reason.CHORD_NOT_RELEASED,
				'The shortcut could not be taken and released after fman quit.'))

	@staticmethod
	def _judge_restart(evidence: RestartEvidence, chord: Chord) -> None:
		if evidence.saved_chord != chord.name:
			raise failed(Reason.SETTING_NOT_SAVED,
				'The shortcut was gone after the restart.')
		if not evidence.other_settings_kept:
			raise failed(Reason.SETTINGS_CHANGED,
				'Other saved settings changed during the restart.')
		if evidence.startup_dialog is not None:
			raise inconclusive(Reason.DIALOG_OPEN,
				'fman showed a dialog after the restart.')
		if evidence.startup_message == IN_USE_MESSAGE % chord.name:
			raise inconclusive(Reason.CHORD_TAKEN,
				'Another program took the shortcut during the restart.')

	def _remove_shortcut(self, chord: Chord) -> None:
		"""Unset the shortcut through fman, or stop fman when that fails."""
		cleanup = CleanupEvidence()
		self._result.cleanup = cleanup
		for _ in range(_REMOVAL_ATTEMPTS):
			try:
				self._fman.dismiss_shortcut_dialog()
				removed = self._fman.record_shortcut(REMOVE_KEY)
				cleanup.shortcut_removed = removed.saved_chord is None
				break
			except Exception as error:
				cleanup.errors.append(str(error))
		if not cleanup.shortcut_removed:
			self._terminate_fman(cleanup)
		probe = self._native.reservation.probe(chord)
		cleanup.chord_released = probe.acquired and probe.released
		if not (cleanup.shortcut_removed and cleanup.chord_released):
			self._stops.append(inconclusive(Reason.CLEANUP_FAILED,
				'The test shortcut was not removed cleanly.'))

	def _terminate_fman(self, cleanup: CleanupEvidence) -> None:
		try:
			process = self._fman.target().process
			self._lifecycle.kill(process.pid, process.created)
			cleanup.fman_terminated = True
		except Exception as error:
			cleanup.errors.append(str(error))
