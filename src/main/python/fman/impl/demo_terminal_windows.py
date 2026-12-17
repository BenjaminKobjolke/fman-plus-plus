"""Track terminal windows opened while recording a demo."""

import logging
import os
from dataclasses import dataclass
from typing import AbstractSet, Sequence

try:
	import win32api
	import win32con
	import win32gui
	import win32process
except ImportError:
	win32api = win32con = win32gui = win32process = None


TERMINAL_WINDOW_CLASSES = frozenset({
	'ConsoleWindowClass',
	'CASCADIA_HOSTING_WINDOW_CLASS',
})
_WM_CLOSE = 0x0010


@dataclass(frozen=True)
class TopWindow:
	hwnd: int
	class_name: str
	process_id: int
	visible: bool


@dataclass(frozen=True)
class RememberTerminalWindows:
	"""Remember the terminal windows already open before an F9 demo step."""


@dataclass(frozen=True)
class RaiseNewTerminalWindows:
	"""Raise terminal windows opened since the demo remembered them."""


@dataclass(frozen=True)
class CloseNewTerminalWindows:
	"""Close terminal windows opened since the demo remembered them."""


def new_terminal_windows(
		before: AbstractSet[int], windows: Sequence[TopWindow], own_pid: int,
) -> list[TopWindow]:
	"""Return new, visible terminal windows owned by another process."""
	return [
		window for window in windows
		if window.hwnd not in before
		and window.visible
		and window.class_name in TERMINAL_WINDOW_CLASSES
		and window.process_id != own_pid
	]


def _enumerate_top_windows() -> list[TopWindow]:
	"""Return visible top-level windows and their classes and process IDs."""
	if win32gui is None or win32process is None:
		logging.getLogger(__name__).warning(
			'Cannot access demo terminal windows because pywin32 is unavailable.'
		)
		return []

	windows = []

	def collect_window(hwnd: int, _data: object) -> None:
		if not win32gui.IsWindowVisible(hwnd):
			return
		class_name = win32gui.GetClassName(hwnd)
		_, process_id = win32process.GetWindowThreadProcessId(hwnd)
		windows.append(TopWindow(hwnd, class_name, process_id, True))

	win32gui.EnumWindows(collect_window, None)
	return windows


def enumerate_top_windows() -> list[TopWindow]:
	"""Enumerate visible top-level windows or raise when observation is unavailable."""
	if win32gui is None or win32process is None:
		raise OSError('Windows window enumeration requires pywin32.')
	return _enumerate_top_windows()


class TerminalWindows:
	"""Raise and close only terminal windows opened during the current demo."""

	def __init__(self, own_pid: int | None = None) -> None:
		self._own_pid = own_pid if own_pid is not None else os.getpid()
		self._before: set[int] = set()
		self._new_handles: list[int] = []

	def remember(self) -> None:
		"""Save the handles of all current top-level windows."""
		self._before = {window.hwnd for window in _enumerate_top_windows()}
		self._new_handles = []

	def raise_new(self) -> int:
		"""Raise new terminal windows above fman and return their count."""
		if win32con is None or win32gui is None:
			logging.getLogger(__name__).warning(
				'Cannot raise demo terminal windows because pywin32 is unavailable.'
			)
			return 0

		windows = new_terminal_windows(
			self._before, _enumerate_top_windows(), self._own_pid,
		)
		flags = (
			win32con.SWP_NOMOVE
			| win32con.SWP_NOSIZE
		)
		self._new_handles = [window.hwnd for window in windows]
		for hwnd in self._new_handles:
			win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
			win32gui.SetWindowPos(
				hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags,
			)
		logging.getLogger(__name__).info(
			'Raised %d new demo terminal window(s).', len(self._new_handles),
		)
		return len(self._new_handles)

	def first_new_handle(self) -> int | None:
		"""Return the first new window for a targeted still, if present."""
		return self._new_handles[0] if self._new_handles else None

	def close_new(self) -> None:
		"""Close only the terminal windows retained by ``raise_new``."""
		if win32api is None:
			logging.getLogger(__name__).warning(
				'Cannot close demo terminal windows because pywin32 is unavailable.'
			)
			self._new_handles = []
			return
		for hwnd in self._new_handles:
			win32api.PostMessage(hwnd, _WM_CLOSE, 0, 0)
		self._new_handles = []
