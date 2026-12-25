from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.helper import FmanConnection
from fman.impl.system_context_menu.models import MenuCancelled
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

if is_windows():
	from fman.impl.system_context_menu import native_menu, shell_lifetime
	from fman.impl.system_context_menu.native_menu import NativeMenu
	import win32gui


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class ShowNativeMenuTest(TestCase):
	def test_sends_the_result_before_the_extensions_clean_up(self):
		steps = []
		connection = MagicMock(spec=FmanConnection)
		connection.send_result.side_effect = steps.append
		menu = MagicMock(spec=NativeMenu)
		menu.__enter__.return_value = menu
		menu.__exit__.side_effect = lambda *_: steps.append('clean up')
		menu.return_foreground.side_effect = \
			lambda: steps.append('foreground')
		menu.track.return_value = MenuCancelled()
		with patch.object(shell_lifetime, 'NativeMenu', return_value=menu), \
			patch.object(shell_lifetime, '_ole32'), \
			patch.object(shell_lifetime, '_user32'):
			shell_lifetime.show_native_menu(MagicMock(), connection)
		self.assertEqual(
			['foreground', MenuCancelled(), 'clean up'], steps
		)

	def test_foreground_goes_back_unless_another_window_took_it(self):
		menu = NativeMenu(MagicMock(), MagicMock())
		menu.owner = 5
		for previous, current, expected in (
			(7, 5, [((7,),)]), (7, 6, [((7,),)]), (7, 9, []), (0, 5, []),
			(5, 5, [])
		):
			with self.subTest(previous=previous, current=current), \
				patch.object(native_menu, 'win32gui') as gui, \
				patch.object(
					native_menu, 'belongs_to_us', lambda window: window in (5, 6)
				):
				gui.error = win32gui.error
				gui.GetForegroundWindow.return_value = previous
				menu._take_foreground()
				gui.reset_mock()
				gui.GetForegroundWindow.return_value = current
				menu.return_foreground()
				self.assertEqual(
					expected, gui.SetForegroundWindow.call_args_list
				)
