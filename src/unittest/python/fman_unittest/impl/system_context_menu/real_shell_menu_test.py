"""The menus of Windows and its installed extensions, on a hidden desktop."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.helper import FmanConnection
from fman.impl.system_context_menu.models import MenuCancelled, \
	MenuEntry, MenuRequest, Modifiers, ShellTarget, TargetKind
from os.path import exists, expanduser, join
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock

import os

if is_windows():
	from fman.impl.system_context_menu import shell_menu
	from fman.impl.system_context_menu.com import com_method, parse_iid, \
		release
	from fman.impl.system_context_menu.shell_lifetime import show_native_menu
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		get_texts, is_enabled, show_on_hidden_desktop
	from win32con import VK_DOWN, VK_ESCAPE, VK_RIGHT, VK_UP
	import ctypes
	import win32gui

ITEMS, BACKGROUND = TargetKind.ITEMS, TargetKind.BACKGROUND


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class RealShellMenuTest(TestCase):
	def setUp(self):
		# Resolved, because TEMP may contain a short name.
		self.directory = os.path.realpath(
			self.enterContext(TemporaryDirectory())
		)
		self.folder = join(self.directory, 'folder')
		self.file = join(self.directory, 'ä 日本 100%25 &a.txt')
		os.mkdir(self.folder)
		with open(self.file, 'w'):
			pass

	def test_file_with_a_nested_menu(self):
		def use(driver):
			menu = self._expand(driver)
			# "Send to", which is filled when it opens.
			position = max(
				i for i in range(win32gui.GetMenuItemCount(menu))
				if win32gui.GetSubMenu(menu, i)
			)
			driver.move_to(menu, position)
			driver.press(VK_RIGHT)
			nested = driver.wait_for_popups(3)[-1]
			self.assertGreater(len(get_texts(nested)), 1)
			driver.press(VK_ESCAPE)
			driver.wait_for_popups(2)
			driver.press(VK_ESCAPE)
			driver.wait_for_popups(1)
			driver.press(VK_ESCAPE)
		self.assertEqual(MenuCancelled(), self._show(use, ITEMS, self.file))

	def test_folder(self):
		self._show_and_cancel(ITEMS, self.folder)

	def test_multiple_selection(self):
		self._show_and_cancel(ITEMS, self.file, self.folder)

	def test_background(self):
		self._show_and_cancel(BACKGROUND, self.directory)

	def test_drive(self):
		self._show_and_cancel(ITEMS, os.environ['SystemDrive'] + '\\')

	def test_missing_file_only_disables_the_submenu(self):
		def use(driver):
			menu = self._expand(driver)
			self.assertEqual(1, len(get_texts(menu)))
			self.assertFalse(is_enabled(menu, 0))
			driver.press(VK_ESCAPE, VK_ESCAPE)
		missing = join(self.directory, 'missing')
		self.assertEqual(
			MenuCancelled(), self._show(use, ITEMS, self.file, missing)
		)

	def _show_and_cancel(self, kind, *paths):
		def use(driver):
			menu = self._expand(driver)
			self.assertGreater(len(get_texts(menu)), 1)
			driver.press(VK_DOWN, VK_ESCAPE)
			driver.wait_for_popups(1)
			driver.press(VK_ESCAPE)
		self.assertEqual(MenuCancelled(), self._show(use, kind, *paths))

	def _expand(self, driver):
		driver.wait_for_popups(1)
		driver.press(VK_UP, VK_RIGHT)
		return driver.wait_for_popups(2)[-1]

	def _show(self, use, kind, *paths):
		request = MenuRequest(
			ShellTarget(kind, paths), (MenuEntry('Copy', '', 1),), (100, 100),
			Modifiers.NONE
		)
		connection = MagicMock(spec=FmanConnection)
		show_on_hidden_desktop(
			lambda: show_native_menu(request, connection), use
		)
		(result,), = [
			call.args for call in connection.send_result.call_args_list
		]
		return result


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class BindItemsTest(TestCase):
	def test_known_folders_keep_their_real_parent(self):
		# Windows files the first two under different parents by itself.
		home = expanduser('~')
		paths = [
			path for path in (join(home, 'Desktop'), join(home, 'AppData'))
			if exists(path)
		]
		self.assertEqual(paths, self._bind(paths))

	def test_drive(self):
		drive = os.environ['SystemDrive'] + '\\'
		self.assertEqual([drive], self._bind([drive]))
		self.assertEqual([drive + 'Windows'], self._bind([drive + 'Windows']))

	def _bind(self, paths):
		"""The paths of the items that the shell would act on."""
		ctypes.windll.ole32.OleInitialize(None)
		with shell_menu.ItemIds() as ids:
			folder, children = shell_menu.bind_items(paths, ids)
			try:
				return [self._get_path(folder, child) for child in children]
			finally:
				release(folder)

	def _get_path(self, folder, child):
		item, name = ctypes.c_void_p(), ctypes.c_wchar_p()
		create = ctypes.windll.shell32.SHCreateItemWithParent
		create.restype = ctypes.HRESULT
		create.argtypes = (ctypes.c_void_p,) * 5
		create(
			None, folder, child,
			parse_iid('43826d1e-e718-42ee-bc55-a1e261c37bfe'),
			ctypes.byref(item)
		)
		self.addCleanup(release, item)
		sigdn_filesyspath = 0x80058000
		com_method(5, ctypes.c_uint, ctypes.c_void_p)(
			item, sigdn_filesyspath, ctypes.byref(name)
		)
		return name.value
