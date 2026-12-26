"""Shows the helper's menu with a fake shell extension, on a hidden desktop."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuEntry, MenuRequest, \
	Modifiers, ShellTarget, TargetKind
from unittest import TestCase
from unittest.mock import patch

if is_windows():
	from fman.impl.system_context_menu import native_menu
	from fman.impl.system_context_menu.native_menu import NativeMenu
	from fman.impl.system_context_menu.shell_menu import ShellMenu
	from fman_unittest.impl.system_context_menu.fake_extension import \
		FakeExtension
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		show_on_hidden_desktop
	from win32con import VK_RIGHT, VK_UP

SEPARATOR = MenuEntry('-', '', None)
ENTRIES = (
	SEPARATOR, MenuEntry('Cu&t', 'ctrl+x', 2), SEPARATOR, SEPARATOR,
	MenuEntry('&Copy', '', 70000), SEPARATOR
)


class NativeMenuCase(TestCase):
	def setUp(self):
		self.extension = FakeExtension()
		self.binds = []
		self.activities = []
		# Whoever uses this computer may be typing.
		patcher = patch.object(
			native_menu, 'get_pressed_modifiers', return_value=Modifiers.NONE
		)
		self.get_pressed_modifiers = patcher.start()
		self.addCleanup(patcher.stop)

	def _show(
		self, use, position=(200, 150), bind=None, after=lambda *_: None,
		entries=ENTRIES
	):
		self.request = MenuRequest(
			ShellTarget(TargetKind.ITEMS, ('C:\\a.txt',)), entries, position,
			Modifiers.NONE
		)
		def show():
			with NativeMenu(
				self.request, self.activities.append, bind or self._bind
			) as menu:
				self.owner = menu.owner
				result = menu.track()
				after(menu, result)
				return result
		return show_on_hidden_desktop(show, use)

	def _bind(self, request, owner):
		self.binds.append((request, owner))
		return ShellMenu(self.extension.pointer, 0)

	def _expand(self, driver):
		driver.wait_for_popups(1)
		driver.press(VK_UP, VK_RIGHT)
		return driver.wait_for_popups(2)[-1]
