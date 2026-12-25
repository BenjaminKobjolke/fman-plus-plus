from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuRequest, Modifiers, \
	ShellTarget, TargetKind
from unittest import TestCase, skipUnless
from unittest.mock import patch

if is_windows():
	from fman.impl.system_context_menu import com
	from fman.impl.system_context_menu.shell_menu import ShellMenu, \
		get_query_flags
	from fman_unittest.impl.system_context_menu.fake_extension import \
		E_FAIL, FakeExtension
	import ctypes
	import win32con
	import win32gui

_IDS = range(1, 0x8000)
_FLAGS = 0x80


@skipUnless(is_windows(), 'Windows shell extensions')
class ShellMenuTest(TestCase):
	def setUp(self):
		self.menu = win32gui.CreatePopupMenu()
		self.addCleanup(win32gui.DestroyMenu, self.menu)

	def test_populate_hands_out_only_the_given_ids(self):
		extension, shell_menu = self._create()
		shell_menu.populate(self.menu, _IDS)
		self.assertEqual([(0, 1, 0x7FFF, _FLAGS)], extension.queries)
		self.assertEqual(3, win32gui.GetMenuItemCount(self.menu))

	def test_populate_reports_failure(self):
		_, shell_menu = self._create(error=E_FAIL)
		with self.assertRaises(OSError):
			shell_menu.populate(self.menu, _IDS)

	def test_messages_prefer_version_3_and_keep_its_answer(self):
		extension, shell_menu = self._create()
		answer = (win32con.MNC_SELECT << 16) | 2
		extension.results[win32con.WM_MENUCHAR] = answer
		self.assertEqual(
			answer, shell_menu.handle_message(win32con.WM_MENUCHAR, 97, -5)
		)
		self.assertEqual([(3, win32con.WM_MENUCHAR, 97, -5)], extension.messages)

	def test_messages_fall_back_to_version_2(self):
		extension, shell_menu = self._create(versions=(2,))
		for message, expected in (
			(win32con.WM_INITMENUPOPUP, 0), (win32con.WM_MEASUREITEM, 1),
			(win32con.WM_DRAWITEM, 1)
		):
			with self.subTest(message=message):
				self.assertEqual(
					expected, shell_menu.handle_message(message, 0, 0)
				)
		self.assertEqual([2, 2, 2], [version for version, *_ in extension.messages])

	def test_version_2_does_not_know_menu_characters(self):
		extension, shell_menu = self._create(versions=(2,))
		self.assertIsNone(shell_menu.handle_message(win32con.WM_MENUCHAR, 97, 0))
		self.assertEqual([], extension.messages)

	def test_version_1_handles_no_messages(self):
		_, shell_menu = self._create(versions=())
		self.assertIsNone(
			shell_menu.handle_message(win32con.WM_INITMENUPOPUP, 0, 0)
		)

	def test_refused_message_is_not_handled(self):
		for versions in ((2, 3), (2,)):
			with self.subTest(versions=versions):
				extension, shell_menu = self._create(versions=versions)
				extension.message_error = E_FAIL
				self.assertIsNone(
					shell_menu.handle_message(win32con.WM_DRAWITEM, 0, 0)
				)

	def test_release_gives_up_every_reference_once(self):
		for versions in ((2, 3), (2,), ()):
			with self.subTest(versions=versions):
				extension, shell_menu = self._create(versions=versions)
				shell_menu.release()
				self.assertEqual(0, extension.references)

	def test_only_crashes_end_the_process(self):
		for code, is_crash in (
			(0xC0000005, True), (0xE06D7363, True), (0x80004005, False),
			(0xD0000022, False)
		):
			def fail(code=code):
				raise ctypes.WinError(ctypes.c_long(code).value)
			with self.subTest(code=hex(code)), \
				patch.object(com._kernel32, 'TerminateProcess') as terminate:
				with self.assertRaises(OSError):
					com.call(fail)
				self.assertEqual(is_crash, terminate.called)

	def test_query_flags(self):
		items, background = TargetKind.ITEMS, TargetKind.BACKGROUND
		for kind, modifiers, expected in (
			(items, Modifiers.NONE, 0x1080),
			(items, Modifiers.CONTROL, 0x1080),
			(items, Modifiers.SHIFT | Modifiers.CONTROL, 0x1180),
			(background, Modifiers.NONE, 0x1000),
			(background, Modifiers.SHIFT, 0x1100)
		):
			with self.subTest(kind=kind, modifiers=modifiers):
				self.assertEqual(expected, get_query_flags(MenuRequest(
					ShellTarget(kind, ('C:\\',)), (), (0, 0), modifiers
				)))

	def _create(self, **kwargs):
		extension = FakeExtension(**kwargs)
		return extension, ShellMenu(extension.pointer, _FLAGS)
