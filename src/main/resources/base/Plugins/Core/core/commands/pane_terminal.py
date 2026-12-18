"""Commands for mounting a terminal in a pane: ConPTY on Windows, a pty on macOS."""
from core.commands.pane_view import PANE_FONT_SIZE_KEY, pane_font
from core.font_size import current_font_size
from core.pane_terminal.view import PaneTerminalView
from core.settings import SETTINGS_FILE, get_setting
from core.textviewer_pane import begin_new_view
from fman import DirectoryPaneCommand, PLATFORM, show_alert
from fman.impl.util.qt.thread import run_in_main_thread
from fman.url import splitscheme

__all__ = []

if PLATFORM in ('Windows', 'Mac'):
	class ToggleTerminalInPane(DirectoryPaneCommand):
		aliases = ('Toggle terminal in pane',)
		usable_in_viewer = True

		@run_in_main_thread
		def __call__(self):
			pane = self.pane
			view = pane.get_mounted_widget()
			if isinstance(view, PaneTerminalView):
				follow = get_setting(
					SETTINGS_FILE, 'pane_terminal_follow_cwd', True
				)
				view.close_terminal(follow)
				return

			url = pane.get_path()
			scheme, _path = splitscheme(url)
			if scheme != 'file://':
				show_alert(
					"Can currently open the terminal only in local directories."
				)
				return
			view_data = begin_new_view(pane)
			if view_data is None:
				return
			_widget, bg, fg = view_data
			try:
				view = PaneTerminalView(
					pane, url, bg, fg, lambda: pane.unmount_widget(),
					current_font_size(
						PANE_FONT_SIZE_KEY, lambda: pane_font(pane)
					),
				)
			except OSError as error:
				# Such as a $SHELL that no longer exists, or a folder that
				# vanished: the user can fix it, so it is not a crash report.
				show_alert('Could not start the terminal: %s' % error)
				return
			pane.mount_widget(view)

	__all__.append('ToggleTerminalInPane')
