"""How long the helper lives for an action, on a hidden desktop."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.helper import FmanConnection
from fman.impl.system_context_menu.models import MenuRequest, Modifiers, \
	ShellTarget, TargetKind
from functools import partial
from threading import Thread
from time import monotonic, sleep
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

if is_windows():
	from fman.impl.system_context_menu import shell_lifetime
	from fman.impl.system_context_menu.com import release
	from fman.impl.system_context_menu.native_menu import NativeMenu
	from fman.impl.system_context_menu.shell_menu import ShellMenu
	from fman_unittest.impl.system_context_menu.fake_extension import \
		E_FAIL, FakeExtension
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		show_on_hidden_desktop
	from win32con import VK_RETURN, VK_RIGHT, VK_UP
	import ctypes
	import win32con
	import win32gui


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class ActionLifetimeTest(TestCase):
	def setUp(self):
		self.extension = FakeExtension()
		self.connection = MagicMock(spec=FmanConnection)
		self.connection.start_action.return_value = True

	def test_fman_knows_before_the_action_starts(self):
		self.extension.on_invoke = \
			self.connection.start_action.assert_called_once_with
		self._invoke()
		self.assertEqual(1, len(self.extension.invocations))
		self.connection.send_result.assert_not_called()

	def test_nothing_runs_when_fman_does_not_answer(self):
		self.connection.start_action.return_value = False
		self._invoke()
		self.assertEqual([], self.extension.invocations)
		self.assertEqual(0, self.extension.references)

	def test_failed_action_is_not_repeated(self):
		self.extension.invoke_error = E_FAIL
		self._invoke()
		self.assertEqual(1, len(self.extension.invocations))

	def test_waits_for_threads_of_the_action(self):
		for get_reference in ('SHGetThreadRef', 'GetProcessReference'):
			with self.subTest(get_reference=get_reference):
				self.extension = FakeExtension()
				references = []
				def work(reference):
					sleep(1)
					references.append(self.extension.references)
					release(reference)
				def start_thread():
					reference = ctypes.c_void_p()
					getattr(ctypes.windll.shcore, get_reference)(
						ctypes.byref(reference)
					)
					Thread(target=work, args=(reference,)).start()
				self.extension.on_invoke = start_thread
				self._invoke()
				self.assertEqual(1, len(references))
				self.assertGreater(references[0], 0)
				self.assertEqual(0, self.extension.references)

	def test_waits_for_windows_of_the_action(self):
		windows = []
		self.extension.on_invoke = lambda: windows.append(win32gui.CreateWindow(
			'STATIC', '', win32con.WS_POPUP | win32con.WS_VISIBLE, 0, 0, 9, 9,
			self.extension.invocations[0].owner, 0, 0, None
		))
		def close(driver):
			driver.wait_until(lambda: windows)
			sleep(1)
			self.assertTrue(win32gui.IsWindow(windows[0]))
			self.assertGreater(self.extension.references, 0)
			win32gui.PostMessage(windows[0], win32con.WM_CLOSE, 0, 0)
		self._invoke(close)

	def test_ignores_indicators_of_windows_itself(self):
		window = []
		def show_indicator():
			window.append(win32gui.CreateWindowEx(
				win32con.WS_EX_NOACTIVATE, 'STATIC', '',
				win32con.WS_POPUP | win32con.WS_VISIBLE, 0, 0, 9, 9, 0, 0, 0,
				None
			))
		self.extension.on_invoke = show_indicator
		self._invoke()
		self.assertEqual(1, len(window))

	def test_waits_a_moment_for_late_windows(self):
		start = monotonic()
		self._invoke(settle_seconds=1)
		self.assertGreater(monotonic() - start, 1)

	def test_close_request_ends_that_moment(self):
		def close(driver):
			driver.wait_until(lambda: self.extension.invocations)
			win32gui.PostMessage(driver.owner(), win32con.WM_CLOSE, 0, 0)
		start = monotonic()
		self._invoke(close, settle_seconds=40)
		self.assertLess(monotonic() - start, 20)

	def test_keeps_copied_files_after_the_helper_ended(self):
		for owner, expected in ((self._own_window, 1), (lambda: 0, 0)):
			with self.subTest(expected=expected), patch.object(
				shell_lifetime, '_get_clipboard_owner', side_effect=owner
			), patch.object(shell_lifetime, '_flush_clipboard') as flush:
				self._invoke()
				self.assertEqual(expected, flush.call_count)

	def _own_window(self):
		return self.extension.invocations[-1].owner

	def _invoke(self, then=lambda _: None, settle_seconds=.1):
		def use(driver):
			driver.wait_for_popups(1)
			driver.press(VK_UP, VK_RIGHT)
			driver.wait_for_popups(2)
			driver.press(VK_UP, VK_RETURN)
			then(driver)
		request = MenuRequest(
			ShellTarget(TargetKind.ITEMS, ('C:\\a.txt',)), (), (200, 150),
			Modifiers.NONE
		)
		bind = lambda *_: ShellMenu(self.extension.pointer, 0)
		with patch.object(
			shell_lifetime, 'NativeMenu', partial(NativeMenu, bind=bind)
		), patch.object(shell_lifetime, '_SETTLE_SECONDS', settle_seconds):
			show_on_hidden_desktop(
				lambda: shell_lifetime.show_native_menu(request, self.connection),
				use
			)
