"""fman's real helper with the menus and dialogs of Windows.

action_test.py and frozen_helper_test.py run this file on a hidden desktop, in
a process of its own: Windows opens dialogs from new threads, which follow the
process.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fman.impl.system_context_menu.models import MenuCancelled, \
	ShellInvoked, ShellTarget, TargetKind
from fman.impl.system_context_menu.process import HelperCommand, \
	get_helper_command
from fman.impl.system_context_menu.recovery import HelperSupervisor
from fman_unittest.impl.system_context_menu.helper_process_case import \
	REQUEST, SupervisorCase, TIMEOUT_SECONDS
from fman_unittest.impl.system_context_menu.helper_stand_in import \
	LONG_SECONDS
from pathlib import Path
from PyQt5.QtCore import QProcess
from PyQt5.QtGui import QGuiApplication
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TextTestRunner, main

import os
import sys

if sys.platform == 'win32':
	from fman.impl.demo_system_context_menu_capture import capture_menus
	from fman.impl.demo_system_context_menu_win32 import \
		read_window_image, Win32MenuWindows
	from fman.impl.demo_system_context_menu_windows import RecordedMenus
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		MENU_CLASS, MenuDriver
	import win32con
	import win32gui
	import win32process

# Names the packaged fman to use instead of this checkout.
FROZEN_EXE_VARIABLE = 'FMAN_TEST_FROZEN_HELPER'
_DIALOG_CLASS = '#32770'

def get_real_command(channel):
	command = get_helper_command(channel)
	frozen_exe = os.environ.get(FROZEN_EXE_VARIABLE)
	if frozen_exe is None:
		return command
	# Without the path of main.py.
	return HelperCommand(frozen_exe, command.arguments[1:])

class RealActionCase(SupervisorCase):
	@classmethod
	def setUpClass(cls):
		# Not only a QCoreApplication, because the capture makes images.
		cls.app = QGuiApplication([])

	def setUp(self):
		super().setUp()
		self.supervisor = HelperSupervisor(
			lambda *args: self.reports.append(args), get_real_command
		)
		self.results = []
		self.executor = self.enterContext(ThreadPoolExecutor())

	def test_properties_dialog(self):
		directory = os.path.realpath(self.enterContext(TemporaryDirectory()))
		file = Path(directory, 'ä 日本 100%25.txt')
		file.touch()
		driver = self._open_menu(str(file))
		def choose_properties():
			driver.press(win32con.VK_UP, win32con.VK_RIGHT)
			driver.wait_for_popups(2)
			# The last entry.
			driver.press(win32con.VK_UP, win32con.VK_RETURN)
		self._run(choose_properties)
		self.wait_until(lambda: self.results)
		self.assertEqual([ShellInvoked()], self.results)
		self.wait_until(lambda: self.exits or self._get_properties_dialogs(file))
		self.assertEqual([], self.exits, 'The helper exited before showing Properties')
		start = monotonic()
		self.wait_until(lambda: self.exits or monotonic() - start > LONG_SECONDS)
		self.assertEqual(
			[], self.exits, 'The helper exited before Properties was closed'
		)
		self.assertEqual(1, self.supervisor.active_action_count)
		# Look up the file's dialog again in case its window handle changed.
		dialogs = self._get_properties_dialogs(file)
		self.assertEqual(1, len(dialogs), 'Expected a visible Properties dialog')
		dialog, = dialogs
		win32gui.PostMessage(dialog, win32con.WM_CLOSE, 0, 0)
		self._wait_for_exit()
		self._assert_clean_exit()
		self.assertTrue(file.exists())

	def test_close_ends_an_open_menu_without_killing_the_helper(self):
		self._open_menu(os.environ['SystemDrive'] + '\\')
		self.supervisor.close()
		self.assertEqual([MenuCancelled()], self.results)
		self._assert_clean_exit()

	def test_recording_captures_the_menus_of_the_helper(self):
		menus = RecordedMenus(
			Win32MenuWindows(), os.getpid(), TIMEOUT_SECONDS
		)
		self._open_menu(os.path.realpath(__file__))
		root = self._run_steps(menus.wait_for_root())
		self.assertEqual(self.process_id, menus.owner.process_id)
		child = self._run_steps(menus.open_windows_menu(root))
		nested = self._run_steps(menus.open_nested_menu(child))
		capture = self._run_steps(
			capture_menus(menus, (root, child, nested), read_window_image)
		)
		self.assertEqual(3, len(capture.rects))
		self.assertEqual([], self.results)
		self._run_steps(menus.dismiss())
		self.wait_until(lambda: self.results)
		self.assertEqual([MenuCancelled()], self.results)
		self._wait_for_exit()
		self._assert_clean_exit()

	def _run_steps(self, steps):
		"""In this thread, between the events that fman handles."""
		results = []
		def is_done():
			try:
				next(steps)
			except StopIteration as stop:
				results.append(stop.value)
			return results
		self.wait_until(is_done)
		return results[0]

	def _open_menu(self, path):
		self.supervisor.show(
			replace(REQUEST, target=ShellTarget(TargetKind.ITEMS, (path,))),
			self.results.append
		)
		self.process = self.supervisor.findChild(QProcess)
		self.exits = []
		self.process.finished.connect(lambda *args: self.exits.append(args))
		self.process_id = self.process.processId()
		self.wait_until(lambda: self._get_windows(MENU_CLASS))
		menu, = self._get_windows(MENU_CLASS)
		thread_id, _ = win32process.GetWindowThreadProcessId(menu)
		return MenuDriver(thread_id)

	def _run(self, function):
		"""In another thread, because fman must answer the helper meanwhile."""
		future = self.executor.submit(function)
		self.wait_until(future.done)
		future.result()

	def _get_windows(self, class_name):
		result = []
		def visit(window, _):
			_, process_id = win32process.GetWindowThreadProcessId(window)
			if process_id == self.process_id \
				and win32gui.IsWindowVisible(window) \
				and win32gui.GetClassName(window) == class_name:
				result.append(window)
		try:
			win32gui.EnumWindows(visit, None)
		except win32gui.error:
			# Fails while the desktop has no windows.
			return []
		return result

	def _get_properties_dialogs(self, file: Path) -> list[int]:
		return [
			window for window in self._get_windows(_DIALOG_CLASS)
			if file.stem in win32gui.GetWindowText(window)
		]

	def _assert_clean_exit(self):
		self.assertEqual([(0, QProcess.NormalExit)], self.exits)
		self.supervisor.report_failures()
		self.assertEqual([], self.reports)

if __name__ == '__main__':
	with open(sys.argv.pop(), 'w', encoding='utf-8') as output:
		main(testRunner=TextTestRunner(output, verbosity=2))
