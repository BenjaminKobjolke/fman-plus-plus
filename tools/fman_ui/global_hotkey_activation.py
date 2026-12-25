"""Press the chord as real keyboard input and watch fman's window toggle."""

from bounded_wait import Timing
from global_hotkey_models import (
	ActivationEvidence, Chord, FmanTarget, Reason, WindowObservation, failed,
	inconclusive,
)
from global_hotkey_session import HotkeySession
from global_hotkey_windows import NativeDesktop

# Qt learns of its activation slightly after Windows reports the foreground.
_ACTIVATION_SETTLE_SECONDS = .3


class ActivationCheck:
	def __init__(self, fman: HotkeySession, native: NativeDesktop,
			timing: Timing) -> None:
		self._fman = fman
		self._native = native
		self._timing = timing

	def run(self, chord: Chord, evidence: ActivationEvidence) -> None:
		"""Bring a minimized fman forward with the chord, then minimize it."""
		target = self._fman.target()
		self.observe(target)
		self._native.receiver.open()
		try:
			self._put_in_background(target, evidence)
			self._press(chord, target, receiver_in_front=True)
			evidence.activated = self._wait(target, lambda window:
				window.visible and not window.minimized and window.foreground)
			if evidence.activated is None:
				raise self._no_activation(target)
			self._timing.sleep(_ACTIVATION_SETTLE_SECONDS)
			self._press(chord, target, receiver_in_front=False)
			evidence.minimized = self._wait(
				target, lambda window: window.minimized)
			if evidence.minimized is None:
				raise self._no_minimization(target)
		finally:
			try:
				if self._is_owned(self._native.windows.observe(target.hwnd), target):
					self._native.windows.restore(target.hwnd)
			finally:
				self._native.receiver.close()

	def observe(self, target: FmanTarget) -> WindowObservation:
		window = self._native.windows.observe(target.hwnd)
		if not self._is_owned(window, target):
			raise inconclusive(Reason.OWNERSHIP_LOST,
				'The window does not belong to the session\'s fman.')
		return window

	def require_safe_input(self) -> None:
		if not self._native.is_available():
			raise inconclusive(Reason.DESKTOP_UNAVAILABLE,
				'The Windows desktop is locked or not receiving input.')
		if self._native.keyboard.any_key_held():
			raise inconclusive(Reason.KEYS_HELD,
				'A key or mouse button is held down.')

	def _put_in_background(self, target: FmanTarget,
			evidence: ActivationEvidence) -> None:
		self._native.windows.minimize(target.hwnd)
		evidence.background = self._wait(target, lambda window: window.minimized)
		if evidence.background is None:
			raise inconclusive(Reason.NOT_OBSERVED,
				'fman\'s window could not be minimized for the check.')
		if not self._timing.phase().wait_until(
				self._native.receiver.take_foreground):
			raise inconclusive(Reason.FOREGROUND_DENIED,
				'Windows did not let the check window come to the front.')

	def _press(self, chord: Chord, target: FmanTarget,
			receiver_in_front: bool) -> None:
		if self._fman.target() != target:
			raise inconclusive(Reason.OWNERSHIP_LOST, 'fman was replaced.')
		self.require_safe_input()
		window = self.observe(target)
		in_front = self._native.receiver.is_foreground() \
			if receiver_in_front else window.foreground
		if not in_front:
			raise inconclusive(Reason.FOREGROUND_LOST,
				'Another window came to the front before the key press.')
		self._native.keyboard.send_chord(chord)

	def _wait(self, target: FmanTarget, reached) -> WindowObservation | None:
		def read() -> WindowObservation | None:
			window = self.observe(target)
			return window if reached(window) else None
		return self._timing.phase().poll(read)

	def _no_activation(self, target: FmanTarget) -> Exception:
		window = self.observe(target)
		if self._native.receiver.is_foreground() or window.foreground:
			return failed(Reason.NOT_ACTIVATED,
				'fman did not come to the front after the key press.')
		return inconclusive(Reason.FOREGROUND_LOST,
			'Another window came to the front after the key press.')

	def _no_minimization(self, target: FmanTarget) -> Exception:
		if self.observe(target).foreground:
			return failed(Reason.NOT_MINIMIZED,
				'fman stayed in front after the second key press.')
		return inconclusive(Reason.FOREGROUND_LOST,
			'Another window came to the front after the second key press.')

	@staticmethod
	def _is_owned(window: WindowObservation, target: FmanTarget) -> bool:
		return window.pid == target.process.pid
