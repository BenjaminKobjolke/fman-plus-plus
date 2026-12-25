"""What a recording does with the real menus of Windows, on a hidden desktop.

This shows their appearance and that they close. It cannot show that the
keyboard focus returns, because no window has the foreground there.

Set FMAN_NATIVE_MENU_CAPTURE_OUTPUT to an absolute directory to keep the images.
"""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.helper import FmanConnection
from fman.impl.system_context_menu.models import MenuCancelled, \
	MenuEntry, MenuRequest, Modifiers, ShellTarget, TargetKind
from os.path import join, realpath
from pathlib import Path
from PyQt5.QtCore import QPoint
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication
from tempfile import TemporaryDirectory
from time import sleep
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

import os

if is_windows():
	from fman.impl import demo_system_context_menu_win32
	from fman.impl.demo_system_context_menu_capture import capture_menus
	from fman.impl.demo_system_context_menu_win32 import \
		read_window_image, Win32MenuWindows
	from fman.impl.demo_system_context_menu_windows import RecordedMenus
	from fman.impl.system_context_menu.shell_lifetime import show_native_menu
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		TIMEOUT_SECONDS, on_this_desktop, show_on_hidden_desktop
	from threading import Thread
	import ctypes
	import win32gui

OUTPUT_VARIABLE = 'FMAN_NATIVE_MENU_CAPTURE_OUTPUT'
ROOT, EXPANDED, NESTED = STATES = (
	'windows-menu-root', 'windows-menu-expanded', 'windows-menu-nested'
)
ENTRIES = (
	MenuEntry('Cut', 'ctrl+x', 1), MenuEntry('Copy', 'ctrl+c', 2),
	MenuEntry('-', '', None), MenuEntry('Move to trash', 'Delete', 3)
)
POSITION = 100, 100
_PER_MONITOR_AWARE = 2
_DPI_UNAWARE_CONTEXT = -1


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class RecordedMenusTest(TestCase):
	@classmethod
	def setUpClass(cls):
		# Images need it.
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		# Resolved, because TEMP may contain a short name.
		directory = realpath(self.enterContext(TemporaryDirectory()))
		self.file = join(directory, 'file.txt')
		with open(self.file, 'w'):
			pass

	def test_captures_and_dismisses_repeatedly(self):
		output = os.environ.get(OUTPUT_VARIABLE)
		if output:
			self.assertTrue(
				Path(output).is_absolute(), OUTPUT_VARIABLE + ' is relative'
			)
		for num_opened in range(1, 3):
			with self.subTest(num_opened):
				captures = {}
				self.assertEqual(MenuCancelled(), self._record(captures))
				self._check(captures)
				if output:
					_save(captures, Path(output), num_opened)

	def test_position_and_size_ignore_the_scaling_of_the_caller(self):
		awareness = []
		def print_window_image(_):
			user32 = ctypes.WinDLL('user32')
			user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
			user32.GetAwarenessFromDpiAwarenessContext.argtypes = \
				ctypes.c_void_p,
			awareness.append(user32.GetAwarenessFromDpiAwarenessContext(
				user32.GetThreadDpiAwarenessContext()
			))
			return QImage(30, 20, QImage.Format_RGB32)
		results = []
		def read():
			demo_system_context_menu_win32._user32 \
				.SetThreadDpiAwarenessContext(_DPI_UNAWARE_CONTEXT)
			results.append(read_window_image(win32gui.GetDesktopWindow()))
		with patch.object(
			demo_system_context_menu_win32, 'print_window_image',
			print_window_image
		):
			# In a thread of its own, because it changes the thread.
			thread = Thread(target=read)
			thread.start()
			thread.join()
		self.assertEqual([_PER_MONITOR_AWARE], awareness)
		image, = results
		self.assertEqual(image.image.size(), image.rect.size())

	def test_closed_window_has_no_image(self):
		results = []
		thread = Thread(target=lambda: results.append(read_window_image(1)))
		thread.start()
		thread.join()
		self.assertEqual([None], results)

	def _record(self, captures):
		menus = RecordedMenus(
			Win32MenuWindows(), os.getpid(), TIMEOUT_SECONDS
		)
		def use(_):
			read_image = on_this_desktop(read_window_image)
			popups = []
			def capture(state, steps):
				popups.append(_run(steps))
				captures[state] = \
					_run(capture_menus(menus, tuple(popups), read_image))
			capture(ROOT, menus.wait_for_root())
			capture(EXPANDED, menus.open_windows_menu(popups[0]))
			capture(NESTED, menus.open_nested_menu(popups[1]))
			_run(menus.dismiss())
		request = MenuRequest(
			ShellTarget(TargetKind.ITEMS, (self.file,)), ENTRIES, POSITION,
			Modifiers.NONE
		)
		connection = MagicMock(spec=FmanConnection)
		show_on_hidden_desktop(
			lambda: show_native_menu(request, connection), use
		)
		# Only running a shell action asks for this.
		connection.start_action.assert_not_called()
		(result,), = [
			call.args for call in connection.send_result.call_args_list
		]
		return result

	def _check(self, captures):
		self.assertEqual(STATES, tuple(captures))
		for num_menus, capture in enumerate(captures.values(), 1):
			self.assertEqual(num_menus, len(capture.rects))
			image = QImage.fromData(capture.png, 'PNG')
			self.assertFalse(image.isNull())
			for rect in capture.rects:
				self.assertGreaterEqual(image.width(), rect.width())
				self.assertGreaterEqual(image.height(), rect.height())
		self.assertFalse(captures[ROOT].is_composition)
		self.assertTrue(captures[NESTED].is_composition)
		root, child, nested = captures[NESTED].rects
		self.assertEqual((root, child), captures[EXPANDED].rects)
		self.assertEqual(QPoint(*POSITION), root.topLeft())
		# Each opens next to its parent, wherever there is space.
		self.assertNotEqual(root.left(), child.left())
		self.assertNotEqual(child.left(), nested.left())


def _save(captures, directory, num_opened):
	directory.mkdir(parents=True, exist_ok=True)
	lines = [
		'Real Windows menus on a hidden desktop, opening %d.' % num_opened,
		'They show the appearance. They were then closed with Escape, and no '
		'entry was chosen.',
		'NOT VERIFIED: foreground and keyboard focus. No window has them on '
		'a hidden desktop.', ''
	]
	for state, capture in captures.items():
		name = '%s-%d.png' % (state, num_opened)
		(directory / name).write_bytes(capture.png)
		lines.append('%s: %s' % (
			name, 'several windows, put together at their positions'
			if capture.is_composition else 'one window'
		))
		lines.extend(
			'  x=%d y=%d width=%d height=%d' % rect.getRect()
			for rect in capture.rects
		)
	(directory / ('evidence-%d.txt' % num_opened)).write_text(
		'\n'.join(lines) + '\n', encoding='utf-8'
	)


def _run(steps):
	while True:
		try:
			next(steps)
		except StopIteration as stop:
			return stop.value
		sleep(.01)
