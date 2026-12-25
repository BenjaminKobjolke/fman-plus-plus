"""Send one fixture chord as real Windows keyboard input."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Sequence

from global_hotkey_models import Chord, Reason, inconclusive

_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEY_DOWN_BIT = 0x8000
_VIRTUAL_KEYS = range(0x01, 0xFF)
_ULONG_PTR = ctypes.c_size_t


class _MouseInput(ctypes.Structure):
	_fields_ = (
		('dx', wintypes.LONG), ('dy', wintypes.LONG),
		('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
		('time', wintypes.DWORD), ('dwExtraInfo', _ULONG_PTR),
	)


class _KeyboardInput(ctypes.Structure):
	_fields_ = (
		('wVk', wintypes.WORD), ('wScan', wintypes.WORD),
		('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
		('dwExtraInfo', _ULONG_PTR),
	)


class _InputUnion(ctypes.Union):
	# SendInput rejects a wrong cbSize, and the mouse member sets the real one.
	_fields_ = (('mi', _MouseInput), ('ki', _KeyboardInput))


class Input(ctypes.Structure):
	_fields_ = (('type', wintypes.DWORD), ('union', _InputUnion))


@dataclass(frozen=True)
class KeyStroke:
	virtual_key: int
	released: bool = False


def chord_strokes(chord: Chord) -> tuple[KeyStroke, ...]:
	keys = chord.virtual_keys
	return (*(KeyStroke(key) for key in keys),
		*(KeyStroke(key, released=True) for key in reversed(keys)))


def _send_input(strokes: Sequence[KeyStroke]) -> int:
	inputs = (Input * len(strokes))()
	for item, stroke in zip(inputs, strokes):
		item.type = _INPUT_KEYBOARD
		item.union.ki.wVk = stroke.virtual_key
		item.union.ki.dwFlags = _KEYEVENTF_KEYUP if stroke.released else 0
	return ctypes.windll.user32.SendInput(
		len(inputs), inputs, ctypes.sizeof(Input))


def _is_key_down(virtual_key: int) -> bool:
	return bool(
		ctypes.windll.user32.GetAsyncKeyState(virtual_key) & _KEY_DOWN_BIT)


class SystemKeyboard:
	def __init__(self,
			send: Callable[[Sequence[KeyStroke]], int] = _send_input,
			is_key_down: Callable[[int], bool] = _is_key_down) -> None:
		self._send = send
		self._is_key_down = is_key_down

	def any_key_held(self) -> bool:
		return any(self._is_key_down(key) for key in _VIRTUAL_KEYS)

	def send_chord(self, chord: Chord) -> None:
		strokes = chord_strokes(chord)
		inserted = self._send(strokes)
		if inserted == len(strokes):
			return
		self._release_inserted(strokes[:inserted])
		raise inconclusive(Reason.INPUT_BLOCKED,
			'Windows accepted %d of %d key events.' % (inserted, len(strokes)))

	def _release_inserted(self, inserted: Sequence[KeyStroke]) -> None:
		released = {item.virtual_key for item in inserted if item.released}
		for item in reversed(inserted):
			if item.virtual_key not in released:
				self._send((KeyStroke(item.virtual_key, released=True),))
				released.add(item.virtual_key)
