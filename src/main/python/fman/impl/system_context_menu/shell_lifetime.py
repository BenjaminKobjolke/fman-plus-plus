"""Prepare the helper process for shell extensions and serve one menu."""

from fbs_runtime.application_context import is_frozen
from fman.impl.system_context_menu.com import call, release
from fman.impl.system_context_menu.helper import FmanConnection
from fman.impl.system_context_menu.models import MenuRequest
from fman.impl.system_context_menu.native_menu import NativeMenu, ShellVerb, \
	belongs_to_us
from fman.impl.util.frozen_environment import prepare_frozen_environment
from time import monotonic, sleep
from types import TracebackType
from typing import Optional, Type

import ctypes
import sys
import win32con
import win32event
import win32gui

_PER_MONITOR_AWARE_V2 = -4
# Some extensions open their window from a thread that Windows does not know.
_SETTLE_SECONDS = 1
_POLL_MS = 100
_CLIPBOARD_ATTEMPTS = 10

def show_native_menu(
	request: MenuRequest, connection: FmanConnection
) -> None:
	if is_frozen():
		# Extensions and the programs they start must not find fman's DLLs.
		prepare_frozen_environment(sys._MEIPASS)
	# Positions are physical pixels. Fails harmlessly if it was already set.
	_user32.SetProcessDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
	_ole32.OleInitialize(None)
	try:
		with NativeMenu(request, connection.send_activity) as menu:
			choice = menu.track()
			if isinstance(choice, ShellVerb):
				if connection.start_action():
					_run_action(menu, choice)
			else:
				# Only this process may do it, and what comes next needs it.
				menu.return_foreground()
				# Not later: extensions that hang or crash while they clean up
				# would otherwise lose what the user chose.
				connection.send_result(choice)
	finally:
		_ole32.OleUninitialize()

def _run_action(menu: NativeMenu, verb: ShellVerb) -> None:
	with _ShellReference() as reference:
		try:
			menu.invoke(verb)
		except OSError:
			# Like Explorer, leave it to the action to tell the user. The error
			# may also only mean that the user canceled.
			pass
		_wait_for_action(menu, reference)
	if belongs_to_us(_get_clipboard_owner()):
		_flush_clipboard()

class _ShellReference:
	"""Held by the shell's threads while they need this process."""
	def __enter__(self) -> '_ShellReference':
		self._count = ctypes.c_long()
		self._reference = ctypes.c_void_p()
		call(
			_shcore.SHCreateThreadRef, ctypes.byref(self._count),
			ctypes.byref(self._reference)
		)
		call(_shcore.SHSetThreadRef, self._reference)
		_shcore.SetProcessReference(self._reference)
		self._own_count = self._count.value
		return self
	def __exit__(
		self, exc_type: Optional[Type[BaseException]],
		exc: Optional[BaseException], traceback: Optional[TracebackType]
	) -> None:
		_shcore.SetProcessReference(None)
		call(_shcore.SHSetThreadRef, None)
		release(self._reference)
	@property
	def is_held(self) -> bool:
		return self._count.value > self._own_count

def _wait_for_action(menu: NativeMenu, reference: _ShellReference) -> None:
	"""Its dialogs and threads need this thread's messages and COM objects."""
	idle_since = None
	while True:
		if reference.is_held or _has_dialog():
			idle_since = None
		elif menu.is_closing:
			return
		elif idle_since is None:
			idle_since = monotonic()
			menu.return_foreground()
		elif monotonic() - idle_since >= _SETTLE_SECONDS:
			return
		win32event.MsgWaitForMultipleObjects(
			[], False, _POLL_MS, win32con.QS_ALLINPUT
		)
		win32gui.PumpWaitingMessages()

def _has_dialog() -> bool:
	windows = []
	win32gui.EnumWindows(lambda window, _: windows.append(window), None)
	return any(
		belongs_to_us(window) and _is_for_the_user(window)
		for window in windows
	)

def _is_for_the_user(window: int) -> bool:
	# Windows itself can show indicators for text input, which cannot be
	# activated and stay until the process ends.
	return win32gui.IsWindowVisible(window) and not (
		_user32.GetWindowLongW(window, win32con.GWL_EXSTYLE)
		& win32con.WS_EX_NOACTIVATE
	)

def _flush_clipboard() -> None:
	"""Copied files would otherwise be gone when this process exits."""
	for _ in range(_CLIPBOARD_ATTEMPTS - 1):
		try:
			call(_ole32.OleFlushClipboard)
			return
		except OSError:
			# Another program is using the clipboard.
			sleep(_POLL_MS / 1000)
	call(_ole32.OleFlushClipboard)

_ole32 = ctypes.windll.ole32
_ole32.OleInitialize.restype = ctypes.HRESULT
_ole32.OleInitialize.argtypes = ctypes.c_void_p,
_ole32.OleUninitialize.restype = None
_ole32.OleFlushClipboard.restype = ctypes.HRESULT
_shcore = ctypes.windll.shcore
_shcore.SHCreateThreadRef.restype = ctypes.HRESULT
_shcore.SHCreateThreadRef.argtypes = ctypes.c_void_p, ctypes.c_void_p
_shcore.SHSetThreadRef.restype = ctypes.HRESULT
_shcore.SHSetThreadRef.argtypes = ctypes.c_void_p,
_shcore.SetProcessReference.restype = None
_shcore.SetProcessReference.argtypes = ctypes.c_void_p,
_user32 = ctypes.windll.user32
_user32.SetProcessDpiAwarenessContext.argtypes = ctypes.c_void_p,
_user32.GetWindowLongW.argtypes = ctypes.c_void_p, ctypes.c_int
_get_clipboard_owner = _user32.GetClipboardOwner
_get_clipboard_owner.restype = ctypes.c_void_p
