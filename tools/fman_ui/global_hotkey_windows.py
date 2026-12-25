"""Native Windows objects the global hotkey check owns or observes.

pywin32 is imported on use, so the driver can load this module on any platform.
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
import time

from global_hotkey_input import SystemKeyboard
from global_hotkey_models import (
	Chord, Reason, RegistrationProbe, WindowObservation, inconclusive,
)

# Local\ limits the name to this Windows logon session.
LOCK_NAME = 'Local\\fman-ui-global-hotkey-check'
RECEIVER_TITLE = 'fman global hotkey check'
_RECEIVER_CLASS = 'FmanUiGlobalHotkeyReceiver'
_RECEIVER_SIZE = (420, 120)
_RESERVATION_ID = 0x5A1
_MOD_NOREPEAT = 0x4000


class CheckLock:
	"""Let one native hotkey check run at a time in this Windows logon."""

	def __init__(self, name: str = LOCK_NAME) -> None:
		self._name = name
		self._handle = None

	def __enter__(self) -> 'CheckLock':
		import win32event
		handle = win32event.CreateMutex(None, False, self._name)
		if win32event.WaitForSingleObject(handle, 0) not in (
				win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
			handle.Close()
			raise inconclusive(Reason.CHECK_RUNNING,
				'Another global hotkey check is running.')
		self._handle = handle
		return self

	def __exit__(self, *_exc_info: object) -> None:
		import win32event
		handle, self._handle = self._handle, None
		win32event.ReleaseMutex(handle)
		handle.Close()


class ChordReservation:
	"""Hold a chord on the calling thread, which must also release it."""

	def __init__(self) -> None:
		self._chord: Chord | None = None

	def reserve(self, chord: Chord) -> bool:
		import pywintypes
		import win32gui
		try:
			win32gui.RegisterHotKey(None, _RESERVATION_ID,
				chord.modifiers | _MOD_NOREPEAT, chord.function_key)
		except pywintypes.error:
			return False
		self._chord = chord
		return True

	def release(self) -> bool:
		"""Return whether this thread no longer holds a chord."""
		if self._chord is None:
			return True
		import pywintypes
		import win32gui
		try:
			# pywin32 returns None on success and raises on failure.
			win32gui.UnregisterHotKey(None, _RESERVATION_ID)
		except pywintypes.error:
			return False
		self._chord = None
		return True

	def probe(self, chord: Chord) -> RegistrationProbe:
		"""Report whether the chord is free and was given back."""
		if not self.reserve(chord):
			return RegistrationProbe(acquired=False, released=False)
		return RegistrationProbe(acquired=True, released=self.release())


class ReceiverWindow:
	"""A harmless window that takes the chord when fman does not."""

	def __init__(self) -> None:
		self._hwnd: int | None = None

	def open(self) -> None:
		import win32api
		import win32con
		import win32gui
		instance = win32api.GetModuleHandle(None)
		window_class = win32gui.WNDCLASS()
		window_class.lpszClassName = _RECEIVER_CLASS
		window_class.hInstance = instance
		window_class.hbrBackground = win32con.COLOR_WINDOW + 1
		window_class.lpfnWndProc = {
			message: lambda *_args: 0 for message in (
				win32con.WM_KEYDOWN, win32con.WM_KEYUP,
				win32con.WM_SYSKEYDOWN, win32con.WM_SYSKEYUP)}
		win32gui.RegisterClass(window_class)
		try:
			self._hwnd = win32gui.CreateWindowEx(
				0, _RECEIVER_CLASS, RECEIVER_TITLE,
				win32con.WS_OVERLAPPED | win32con.WS_CAPTION | win32con.WS_VISIBLE,
				win32con.CW_USEDEFAULT, win32con.CW_USEDEFAULT, *_RECEIVER_SIZE,
				0, 0, instance, None)
		except Exception:
			win32gui.UnregisterClass(_RECEIVER_CLASS, instance)
			raise

	def close(self) -> None:
		if self._hwnd is None:
			return
		import win32api
		import win32gui
		hwnd, self._hwnd = self._hwnd, None
		if win32gui.IsWindow(hwnd):
			win32gui.DestroyWindow(hwnd)
		win32gui.UnregisterClass(_RECEIVER_CLASS, win32api.GetModuleHandle(None))

	def take_foreground(self) -> bool:
		"""Ask for the foreground once; Windows may refuse, and that stands."""
		if self.is_foreground():
			return True
		_set_foreground(self._hwnd)
		return self.is_foreground()

	def is_foreground(self) -> bool:
		import win32gui
		return self._hwnd is not None and \
			win32gui.GetForegroundWindow() == self._hwnd


@dataclass(frozen=True)
class ForegroundWindow:
	hwnd: int
	pid: int | None


class WindowObserver:
	def observe(self, hwnd: int) -> WindowObservation:
		import win32gui
		pid = _window_pid(hwnd)
		if pid is None:
			return WindowObservation(hwnd, None, False, False, False)
		return WindowObservation(
			hwnd, pid, bool(win32gui.IsWindowVisible(hwnd)),
			bool(win32gui.IsIconic(hwnd)),
			win32gui.GetForegroundWindow() == hwnd)

	def minimize(self, hwnd: int) -> None:
		import win32con
		self._show(hwnd, win32con.SW_MINIMIZE)

	def restore(self, hwnd: int) -> None:
		import win32con
		self._show(hwnd, win32con.SW_SHOWNOACTIVATE)

	def foreground_window(self) -> ForegroundWindow:
		import win32gui
		hwnd = win32gui.GetForegroundWindow()
		return ForegroundWindow(hwnd, _window_pid(hwnd))

	def restore_foreground(self, original: ForegroundWindow,
			replaceable: Collection[int]) -> None:
		"""Give the foreground back unless the user has moved on meanwhile."""
		current = self.foreground_window().hwnd
		if original.pid is None or current not in (0, *replaceable) or \
				_window_pid(original.hwnd) != original.pid:
			return
		_set_foreground(original.hwnd)

	@staticmethod
	def _show(hwnd: int, command: int) -> None:
		# The asynchronous call cannot hang on an fman that stopped responding.
		import ctypes
		ctypes.windll.user32.ShowWindowAsync(hwnd, command)


def _window_pid(hwnd: int) -> int | None:
	import win32gui
	import win32process
	if not hwnd or not win32gui.IsWindow(hwnd):
		return None
	return win32process.GetWindowThreadProcessId(hwnd)[1] or None


def _set_foreground(hwnd: int | None) -> None:
	import pywintypes
	import win32gui
	try:
		win32gui.SetForegroundWindow(hwnd)
	except pywintypes.error:
		# Windows denied it; callers read the actual foreground window.
		pass


def input_desktop_available() -> bool:
	"""Whether this process runs on the unlocked desktop that receives input."""
	import pywintypes
	import win32api
	import win32con
	import win32service
	try:
		desktops = (
			win32service.OpenInputDesktop(0, False, win32con.DESKTOP_READOBJECTS),
			win32service.GetThreadDesktop(win32api.GetCurrentThreadId()))
		names = {win32service.GetUserObjectInformation(
			desktop, win32con.UOI_NAME) for desktop in desktops}
	except pywintypes.error:
		return False
	return len(names) == 1


def pumping_sleep(seconds: float) -> None:
	"""Sleep, but keep this thread's receiver window responsive."""
	import win32gui
	win32gui.PumpWaitingMessages()
	time.sleep(seconds)


@dataclass(frozen=True)
class NativeDesktop:
	lock: CheckLock = field(default_factory=CheckLock)
	reservation: ChordReservation = field(default_factory=ChordReservation)
	receiver: ReceiverWindow = field(default_factory=ReceiverWindow)
	windows: WindowObserver = field(default_factory=WindowObserver)
	keyboard: SystemKeyboard = field(default_factory=SystemKeyboard)
	is_available: Callable[[], bool] = input_desktop_available
	sleep: Callable[[float], None] = pumping_sleep
