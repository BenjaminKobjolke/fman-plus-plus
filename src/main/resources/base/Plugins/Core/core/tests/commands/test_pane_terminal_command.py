"""Starting the pane terminal reports a shell that cannot start."""
from fman import PLATFORM
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch


@skipUnless(PLATFORM in ('Windows', 'Mac'), 'The pane terminal exists there')
class ToggleTerminalInPaneTest(TestCase):
	@classmethod
	def setUpClass(cls):
		# The command runs in the main thread, which needs an application.
		from PyQt5.QtWidgets import QApplication
		cls._app = QApplication.instance() or QApplication([])

	def test_a_shell_that_cannot_start_is_reported_not_raised(self):
		from core.commands.pane_terminal import ToggleTerminalInPane
		pane = MagicMock()
		pane.get_mounted_widget.return_value = None
		pane.get_path.return_value = 'file:///tmp'
		error = FileNotFoundError(2, 'No such file or directory', '/bad/zsh')

		class FailingView:
			def __init__(self, *args):
				raise error
		with patch('core.commands.pane_terminal.begin_new_view',
				return_value=(None, '#000', '#fff')), \
				patch('core.commands.pane_terminal.PaneTerminalView', FailingView), \
				patch('core.commands.pane_terminal.current_font_size',
					return_value=12), \
				patch('core.commands.pane_terminal.show_alert') as alert:
			ToggleTerminalInPane(pane)()
		self.assertIn('/bad/zsh', alert.call_args.args[0])
		pane.mount_widget.assert_not_called()
