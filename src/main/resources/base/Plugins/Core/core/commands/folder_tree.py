"""Commands for opening and configuring the folder tree pane view."""
from core.commands.hidden_files import _is_showing_hidden_files
from core.commands.pane_view import PANE_FONT_SIZE_KEY
from core.commands.transfer import drop_command
from core.commands.util import get_opposite_pane
from core.font_size import get_saved_font_size
from core.folder_tree import (
	FOLLOW_CURSOR_KEY, TREE_LINES_KEY, TREE_ROOT_KEY, rooted_ancestors,
)
from core.folder_tree_view import FolderTreeActions, FolderTreeView
from core.settings import get_setting, save_setting, SETTINGS_FILE
from core.textviewer_pane import begin_new_view
from fman import ApplicationCommand, DirectoryPaneCommand, show_status_message
from fman.impl.view.backgrounds import TRANSPARENT_PROPERTY, set_transparent
from fman.impl.util.qt.thread import run_in_main_thread
from fman.url import as_human_readable

__all__ = [
	'ToggleFolderTree', 'ToggleFolderTreeLines', 'ToggleTreeFollowsCursor',
	'SetFolderTreeRoot', 'ResetFolderTreeRoot',
]
_FolderTreeView = FolderTreeView
_COMMAND_PALETTE = 'command_palette'


class ToggleFolderTree(DirectoryPaneCommand):
	aliases = ('Toggle folder tree',)
	@run_in_main_thread
	def __call__(self, url=None):
		if isinstance(self.pane.get_mounted_widget(), _FolderTreeView):
			self.pane.unmount_widget()
			return
		if begin_new_view(self.pane) is None:
			return
		def navigate(url):
			panes = self.pane.window.get_panes()
			if len(panes) == 1:
				self.pane.unmount_widget()
				self.pane.set_path(url)
			else:
				get_opposite_pane(self.pane).set_path(url)
		def drop(urls, dest_dir, is_copy):
			self.pane.run_command(
				drop_command(urls, dest_dir, is_copy),
				{'files': urls, 'dest_dir': dest_dir}
			)
		widget = self.pane._widget
		actions = FolderTreeActions(
			navigate, self.pane.unmount_widget, drop,
			lambda: self.pane.run_command('switch_panes'),
			lambda: self.pane.run_command(_COMMAND_PALETTE),
			lambda event: widget._controller.handle_shortcut(widget, event),
			renamed=lambda url, new_name:
				widget._controller.on_file_renamed(widget, url, new_name)
		)
		view = FolderTreeView(
			_is_showing_hidden_files(self.pane), actions,
			get_setting(SETTINGS_FILE, FOLLOW_CURSOR_KEY, False),
			widget._model._fs._icon_provider,
			widget, fs=widget._model._fs
		)
		file_view = self.pane._widget._view_mode.visible_view()
		view.set_font_size(get_saved_font_size(PANE_FONT_SIZE_KEY))
		view.set_guide_lines(get_setting(SETTINGS_FILE, TREE_LINES_KEY, True))
		view.viewport().setAutoFillBackground(False)
		set_transparent(
			view, file_view.property(TRANSPARENT_PROPERTY)
		)
		path = url or self.pane.get_path()
		self.pane.mount_widget(view)
		view.open_to(
			rooted_ancestors(path, get_setting(SETTINGS_FILE, TREE_ROOT_KEY))
		)


class ToggleTreeFollowsCursor(ApplicationCommand):
	aliases = ('Toggle tree follows cursor',)
	@run_in_main_thread
	def __call__(self):
		_toggle_tree_setting(
			self.window, FOLLOW_CURSOR_KEY, False, 'Tree follows cursor',
			lambda view, enabled: view.set_follow_cursor(enabled)
		)


class ToggleFolderTreeLines(ApplicationCommand):
	aliases = ('Toggle folder tree lines',)
	@run_in_main_thread
	def __call__(self):
		_toggle_tree_setting(
			self.window, TREE_LINES_KEY, True, 'Folder tree lines',
			lambda view, enabled: view.set_guide_lines(enabled)
		)


class SetFolderTreeRoot(DirectoryPaneCommand):
	aliases = ('Set folder tree root here',)
	@run_in_main_thread
	def __call__(self):
		url = self.pane.get_path()
		_save_tree_root(
			self.pane, url, 'Folder tree root: ' + as_human_readable(url)
		)


class ResetFolderTreeRoot(DirectoryPaneCommand):
	aliases = ('Reset folder tree root',)
	@run_in_main_thread
	def __call__(self):
		_save_tree_root(self.pane, None, 'Folder tree shows the whole drive')


def _toggle_tree_setting(window, key, default, label, apply):
	"""Flip a saved tree setting and apply it to every open folder tree."""
	enabled = not get_setting(SETTINGS_FILE, key, default)
	save_setting(SETTINGS_FILE, key, enabled)
	for pane in window.get_panes():
		view = pane.get_mounted_widget()
		if isinstance(view, _FolderTreeView):
			apply(view, enabled)
	state = 'on' if enabled else 'off'
	show_status_message(label + ': ' + state, timeout_secs=3)


def _save_tree_root(pane, root, message):
	"""Save or clear the tree root and re-open this pane's tree with it."""
	save_setting(SETTINGS_FILE, TREE_ROOT_KEY, root)
	show_status_message(message, timeout_secs=3)
	if isinstance(pane.get_mounted_widget(), _FolderTreeView):
		url = pane.get_path()
		pane.unmount_widget()
		pane.run_command('toggle_folder_tree', {'url': url})
