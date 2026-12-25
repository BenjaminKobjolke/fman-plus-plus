"""The hidden desktop leaves nothing behind, also when a test fails."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuCancelled, \
	MenuEntry, MenuRequest, Modifiers, ShellTarget, TargetKind
from fman_unittest.impl.system_context_menu.helper_process_case import \
	is_running
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer, enumerate as get_all_threads
from time import monotonic, sleep
from unittest import TestCase, skipUnless
from unittest.mock import patch

import sys

if is_windows():
	from fman.impl.system_context_menu.native_menu import NativeMenu
	from fman_unittest.impl.system_context_menu import hidden_desktop
	from win32con import VK_ESCAPE
	import win32api
	import win32service

_SPAWN_AND_HANG = '''
from pathlib import Path
from subprocess import Popen
import sys, time
hang = [sys.executable, '-c', 'import time; time.sleep(60)']
Path(sys.argv[1]).write_text(str(Popen(hang).pid))
time.sleep(60)
'''


@skipUnless(is_windows(), 'Hidden desktops need Windows')
class HiddenDesktopTest(TestCase):
	def setUp(self):
		self.threads = _get_threads()

	def test_closed_menu(self):
		def use(driver):
			driver.wait_for_popups(1)
			driver.press(VK_ESCAPE)
		self.assertEqual(MenuCancelled(), self._show(use))
		self._assert_nothing_left()

	def test_failure_while_the_menu_is_open(self):
		def use(driver):
			driver.wait_for_popups(1)
			raise ZeroDivisionError
		with self.assertRaises(ZeroDivisionError):
			self._show(use)
		self._assert_nothing_left()

	def test_menu_that_nobody_closes(self):
		with patch.object(hidden_desktop, 'TIMEOUT_SECONDS', 1):
			with self.assertRaisesRegex(AssertionError, 'was not closed'):
				self._show(lambda driver: driver.wait_for_popups(1))
		self._assert_nothing_left()

	def test_process_that_hangs_is_ended_with_its_children(self):
		file = Path(self.enterContext(TemporaryDirectory()), 'pid.txt')
		with patch.object(hidden_desktop, 'TIMEOUT_SECONDS', 3):
			with self.assertRaisesRegex(AssertionError, 'Timed out'):
				hidden_desktop.run_on_hidden_desktop(
					[sys._base_executable, '-c', _SPAWN_AND_HANG, str(file)]
				)
		self.assertFalse(is_running(int(file.read_text())))
		self._assert_nothing_left()

	def _show(self, use):
		request = MenuRequest(
			ShellTarget(TargetKind.ITEMS, ('C:\\a.txt',)),
			(MenuEntry('Copy', '', 1),), (100, 100), Modifiers.NONE
		)
		def show():
			with NativeMenu(request, lambda _: None) as menu:
				return menu.track()
		return hidden_desktop.show_on_hidden_desktop(show, use)

	def _assert_nothing_left(self):
		self.assertEqual(self.threads, _get_threads())
		name = 'fman-tests-%d' % win32api.GetCurrentProcessId()
		station = win32service.GetProcessWindowStation()
		deadline = monotonic() + 5
		# Windows removes it a moment after its last handle was closed.
		while name in station.EnumDesktops() and monotonic() < deadline:
			sleep(.01)
		self.assertNotIn(name, station.EnumDesktops())


def _get_threads():
	# Without those of the test runner.
	return [t for t in get_all_threads() if not isinstance(t, Timer)]
