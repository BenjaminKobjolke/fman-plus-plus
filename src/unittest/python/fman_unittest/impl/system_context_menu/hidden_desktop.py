"""Show native menus where they neither disturb the user nor need a login."""

from os.path import dirname, join
from subprocess import list2cmdline
from threading import Thread
from time import monotonic, sleep

import ctypes
import sys
import win32api
import win32con
import win32event
import win32gui
import win32process
import win32service

# Extensions can take 15 seconds, more than on the desktop of the user.
TIMEOUT_SECONDS = 50
_MN_GETHMENU = 0x01E1
MENU_CLASS = '#32768'

class MenuDriver:
	"""Presses keys in the menus of one thread and reads what they show."""
	def __init__(self, thread_id):
		self._thread_id = thread_id

	def press(self, *keys):
		for key in keys:
			win32api.PostThreadMessage(
				self._thread_id, win32con.WM_KEYDOWN, key, 0
			)

	def type(self, character):
		"""Post it as a character: translating a key needs keyboard focus."""
		win32api.PostThreadMessage(
			self._thread_id, win32con.WM_CHAR, ord(character), 0
		)

	def click(self, x, y):
		owner = self.owner()
		x, y = win32gui.ScreenToClient(owner, (x, y))
		win32gui.PostMessage(
			owner, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON,
			win32api.MAKELONG(x, y)
		)

	def owner(self):
		return next(
			window for window in self._windows()
			if win32gui.GetClassName(window).startswith('fman')
		)

	def popups(self):
		"""The open menus with the windows that show them, innermost last."""
		result = [
			(win32gui.SendMessage(window, _MN_GETHMENU, 0, 0), window)
			for window in self._windows()
			if win32gui.GetClassName(window) == MENU_CLASS
			and win32gui.IsWindowVisible(window)
		]
		return result[::-1]

	def wait_for_popups(self, count):
		self.wait_until(lambda: len(self.popups()) == count)
		return [menu for menu, _ in self.popups()]

	def move_to(self, menu, position):
		"""Select an entry with the arrow keys."""
		if menu != self.popups()[0][0]:
			# Windows itself selects a submenu's first entry, a bit later.
			self.wait_until(lambda: _get_highlighted(menu) is not None)
		for _ in range(2 * win32gui.GetMenuItemCount(menu)):
			if _get_state(menu, position) & win32con.MF_HILITE:
				return
			before = _get_highlighted(menu)
			self.press(win32con.VK_DOWN)
			# None while Windows moves on. Another key would then go too far.
			self.wait_until(
				lambda: _get_highlighted(menu) not in (None, before)
			)
		raise AssertionError('Entry %d cannot be selected' % position)

	def wait_until(self, condition):
		deadline = monotonic() + TIMEOUT_SECONDS
		while not condition():
			if monotonic() > deadline:
				raise AssertionError('Timed out')
			sleep(.01)

	def _windows(self):
		result = []
		win32gui.EnumThreadWindows(
			self._thread_id, lambda window, _: result.append(window), None
		)
		return result

def get_texts(menu):
	return [
		_get_text(menu, i) for i in range(win32gui.GetMenuItemCount(menu))
	]

def is_enabled(menu, position):
	return not _get_state(menu, position) & win32con.MF_GRAYED

def show_on_hidden_desktop(show, use):
	"""Return show()'s result. use(driver) must get its menus closed."""
	results, errors = [], []
	desktop = _create_desktop()
	def run(function, *args):
		try:
			desktop.SetThreadDesktop()
			results.append(function(*args))
		except BaseException as error:
			errors.append(error)
	def show_menu():
		_ole32.OleInitialize(None)
		driver = MenuDriver(win32api.GetCurrentThreadId())
		user = Thread(target=run, args=(use, driver), daemon=True)
		user.start()
		result = show()
		user.join(TIMEOUT_SECONDS)
		return result
	menu_thread = Thread(target=run, args=(show_menu,), daemon=True)
	menu_thread.start()
	menu_thread.join(2 * TIMEOUT_SECONDS)
	if errors:
		raise errors[0]
	if menu_thread.is_alive():
		raise AssertionError('The menu was not closed')
	# use() ended first, because show_menu() waited for it.
	return results[-1]

def cancel_next_menu():
	"""Hide the menus of the current thread and close the first one."""
	desktop = _create_desktop()
	desktop.SetThreadDesktop()
	driver = MenuDriver(win32api.GetCurrentThreadId())
	def cancel():
		desktop.SetThreadDesktop()
		driver.wait_for_popups(1)
		driver.press(win32con.VK_ESCAPE)
	Thread(target=cancel, daemon=True).start()

def run_on_hidden_desktop(command):
	"""Return the exit code. Hides the windows of all threads."""
	desktop = _create_desktop()
	startup = win32process.STARTUPINFO()
	startup.lpDesktop = 'WinSta0\\' + win32service.GetUserObjectInformation(
		desktop, win32con.UOI_NAME
	)
	process, thread, _, _ = win32process.CreateProcess(
		None, list2cmdline(command), None, None, False, 0, None, None, startup
	)
	if win32event.WaitForSingleObject(process, 2000 * TIMEOUT_SECONDS):
		win32process.TerminateProcess(process, 1)
		raise AssertionError('Timed out')
	return win32process.GetExitCodeProcess(process)

def run_real_actions(test, output):
	"""Run real_action_case.py, which writes its results to a file."""
	script = join(dirname(__file__), 'real_action_case.py')
	# The base executable, because the one of a virtual environment starts
	# another process, which then does not get a request to close.
	exit_code = run_on_hidden_desktop(
		[sys._base_executable, script, str(output)]
	)
	test.assertEqual(0, exit_code, output.read_text(encoding='utf-8'))

def _create_desktop():
	return win32service.CreateDesktop(
		'fman-tests-%d' % win32api.GetCurrentProcessId(), 0,
		win32con.GENERIC_ALL, None
	)

def _get_text(menu, position):
	text = ctypes.create_unicode_buffer(1024)
	_user32.GetMenuStringW(
		menu, position, text, len(text), win32con.MF_BYPOSITION
	)
	return text.value

def _get_state(menu, position):
	# The high byte is the number of entries when the entry is a submenu.
	return win32gui.GetMenuState(menu, position, win32con.MF_BYPOSITION) & 0xFF

def _get_highlighted(menu):
	return next((
		i for i in range(win32gui.GetMenuItemCount(menu))
		if _get_state(menu, i) & win32con.MF_HILITE
	), None)

_ole32 = ctypes.windll.ole32
_user32 = ctypes.windll.user32
_user32.GetMenuStringW.argtypes = (
	ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_int,
	ctypes.c_uint
)
