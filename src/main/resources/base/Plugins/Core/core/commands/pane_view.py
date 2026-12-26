"""Pane-level view state: which panes are visible, and how big their text is.

The font-size cluster keeps `_base_pane_font_size` next to every function that
reads or writes it - it is the theme's own pane font, readable only from a
live view that has not been given an override stylesheet yet, so a second copy
of the global in another module would silently break the icon scaling that
derives from it (see docs/ICONS.md).
"""
from core.commands.util import get_opposite_pane
from core.commands.hidden_files import _forget_pane_info
from core.commands.window import _refresh_window_title
from core.font_size import PANE_FONT_SIZE_KEY, change_font_size, \
	effective_font_size, get_saved_font_size, reset_font_size
from core.folder_tree_view import FolderTreeView
from core.pane_terminal.view import PaneTerminalView
from core.thumbnails import change_thumbnail_size
from fman import DirectoryPaneCommand, DirectoryPaneListener, show_status_message
# Not in fman's __all__, so a star import would not bring these in - the same
# reason commands/theme.py names the icon functions explicitly.
from fman import set_icon_scale, set_palette_font_offset
from fman.impl.util.qt.thread import run_in_main_thread
from PyQt5.QtCore import QTimer

__all__ = [
	'AddPane', 'DecreasePaneFontSize', 'IncreasePaneFontSize', 'InitPaneFontSize',
	'Reload', 'ResetPaneFontSize', 'ShowAllPanes', 'ShowOnlyActivePane',
	'pane_font',
	'SwitchPanes', 'RemovePane'
]

class Reload(DirectoryPaneCommand):

	aliases = ('Reload',)

	def __call__(self):
		self.pane.reload()

class SwitchPanes(DirectoryPaneCommand):
	def __call__(self, pane_index=None):
		if pane_index is None:
			pane = get_opposite_pane(self.pane)
			panes = self.pane.window.get_panes()
			# After the last visible pane, Tab visits the open tool windows.
			wraps = panes.index(pane) == 0 or not pane._widget.isVisible()
			if wraps and self.pane.window._widget.focus_next_tool_window():
				return
		else:
			panes = self.pane.window.get_panes()
			if pane_index >= len(panes):
				return
			pane = panes[pane_index]
		# In single-pane mode (ShowOnlyActivePane) the other pane is hidden;
		# focusing it would move the cursor into a pane the user can't see.
		if not pane._widget.isVisible():
			return
		pane.focus()

class AddPane(DirectoryPaneCommand):
	usable_in_viewer = True
	def is_visible(self):
		return not _any_pane_hidden(self.pane.window.get_panes())
	def __call__(self):
		new_pane = self.pane.window.add_pane()
		new_pane.set_path(self.pane.get_path(), callback=new_pane.focus)

class RemovePane(DirectoryPaneCommand):
	usable_in_viewer = True
	def is_visible(self):
		panes = self.pane.window.get_panes()
		return len(panes) > 1 and not _any_pane_hidden(panes)
	def __call__(self):
		panes = self.pane.window.get_panes()
		if len(panes) < 2:
			return
		neighbour = get_opposite_pane(self.pane)
		_forget_pane_info(self.pane)
		self.pane.window.remove_pane(self.pane)
		neighbour.focus()

def _any_pane_hidden(panes):
	return any(not pane._widget.isVisible() for pane in panes)

class ShowOnlyActivePane(DirectoryPaneCommand):
	usable_in_viewer = True

	def is_visible(self):
		panes = self.pane.window.get_panes()
		return len(panes) > 1 and not _any_pane_hidden(panes)
	@run_in_main_thread
	def __call__(self):
		for pane in self.pane.window.get_panes():
			pane._widget.setVisible(pane is self.pane)
		self.pane.focus()
		_refresh_window_title(self.pane.window)

class ShowAllPanes(DirectoryPaneCommand):
	usable_in_viewer = True

	def is_visible(self):
		return _any_pane_hidden(self.pane.window.get_panes())
	@run_in_main_thread
	def __call__(self):
		for pane in self.pane.window.get_panes():
			pane._widget.setVisible(True)
		self.pane.focus()
		_refresh_window_title(self.pane.window)

# The read/clamp/save/apply algorithm lives in core/font_size (imported
# above) so the text viewer's own zoom can reuse it without a circular
# import - see that module's docstring. Only the two things below are the
# pane's own: the icon-scale baseline, and applying a size to every pane.

# The pane font size before this session zoomed anything, which is what the
# icons are scaled relative to. It can only be read off a live view that has
# not been given an override stylesheet yet, so it is captured once, at the
# first moment either code path has a pane in hand - see docs/ICONS.md.
_base_pane_font_size = None

# How long to wait for another zoom step before applying the size.
_ZOOM_SETTLE_MS = 300

def pane_font(pane):
	# The theme's actual pane font (respects a user Theme.css), read off the
	# live view. Passed to core/font_size as a callable, not a QFont: reaching
	# through a pane that is going away raises, and that has to be caught
	# where the fallback is.
	view = pane._widget._file_view
	# Unpolished (pane not shown yet), font() ignores the style sheet.
	view.ensurePolished()
	return view.font()

@run_in_main_thread
def _apply_pane_font_size(pane, size):
	# size=None removes our override stylesheet so the pane falls back to
	# whatever the app-wide theme (Theme.css) sets. The rename editor is named
	# too: the app-wide QLineEdit rule gives it its own font, not the view's.
	css = '' if size is None else (
		'FileListView, CompactFileView, FileListView #editor, '
		'CompactFileView #editor { font-size: %dpt; }' % size
	)
	pane._widget.set_file_list_style_sheet(css)
	mounted = pane.get_mounted_widget()
	if isinstance(mounted, FolderTreeView):
		mounted.set_font_size(size)
	elif isinstance(mounted, PaneTerminalView):
		# No stylesheet to clear: reset means the theme's pane size.
		mounted.set_font_size(_base_pane_font_size if size is None else size)

def _remember_base_pane_font_size(pane):
	# Call before applying an override to `pane`: afterwards the view reports
	# the override, and the theme's own size is gone for the session.
	global _base_pane_font_size
	if _base_pane_font_size is None:
		_base_pane_font_size = effective_font_size(lambda: pane_font(pane))

def _apply_zoom_scale(size):
	# The palette and window chrome grow by the same number of points as the
	# pane font. The icons still scale proportionally from whatever size the
	# theme or user picked; one factor keeps "Set icon size 48" zooming from
	# 48 rather than Qt's 16.
	if size is None or not _base_pane_font_size:
		factor = 1.0
		offset_pts = 0
	else:
		factor = size / _base_pane_font_size
		offset_pts = round(size - _base_pane_font_size)
	set_icon_scale(factor)
	set_palette_font_offset(offset_pts)

def _apply_to_all_panes(window, size):
	for pane in window.get_panes():
		_apply_pane_font_size(pane, size)
	_apply_zoom_scale(size)

@run_in_main_thread
def _apply_when_zoom_settles(window):
	# Applying restyles the whole app, which is too slow to do for every one of
	# several quick steps. The steps themselves are saved right away.
	timer = getattr(window, '_pane_zoom_timer', None)
	if timer is None:
		timer = window._pane_zoom_timer = QTimer(window._widget)
		timer.setSingleShot(True)
		timer.timeout.connect(lambda: _apply_to_all_panes(
			window, get_saved_font_size(PANE_FONT_SIZE_KEY)
		))
	timer.start(_ZOOM_SETTLE_MS)

# In the main thread because every command runs in a thread of its own: two quick
# steps could otherwise both start from the same saved size, losing one.
@run_in_main_thread
def _change_pane_font_size(window, delta):
	first_pane = window.get_panes()[0]
	# Before the step, not after: once an override is applied the view reports
	# it, and the theme's own size - the icon scale's baseline - is gone.
	_remember_base_pane_font_size(first_pane)
	size = change_font_size(
		PANE_FONT_SIZE_KEY, lambda: pane_font(first_pane),
		lambda _size: _apply_when_zoom_settles(window), delta
	)
	show_status_message('Font size %d' % size, timeout_secs=3)

@run_in_main_thread
def _reset_pane_font_size(window):
	reset_font_size(
		PANE_FONT_SIZE_KEY, lambda _size: _apply_when_zoom_settles(window)
	)
	show_status_message('Font size reset', timeout_secs=3)

class IncreasePaneFontSize(DirectoryPaneCommand):

	aliases = ('Increase font size',)

	def __call__(self):
		if self.pane.is_thumbnail_view():
			change_thumbnail_size(self.pane.window, +1)
			return
		_change_pane_font_size(self.pane.window, +1)

class DecreasePaneFontSize(DirectoryPaneCommand):

	aliases = ('Decrease font size',)

	def __call__(self):
		if self.pane.is_thumbnail_view():
			change_thumbnail_size(self.pane.window, -1)
			return
		_change_pane_font_size(self.pane.window, -1)

class ResetPaneFontSize(DirectoryPaneCommand):

	# Palette-only by design — no default key binding requested.
	aliases = ('Reset font size',)

	def __call__(self):
		_reset_pane_font_size(self.pane.window)

class InitPaneFontSize(DirectoryPaneListener):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		# Mirrors InitHiddenFilesFilter: fman instantiates commands lazily,
		# so re-applying a saved setting on startup has to happen here.
		size = get_saved_font_size(PANE_FONT_SIZE_KEY)
		# Unconditionally, and before applying: this is the only moment in a
		# session where the pane still reports the theme's own font size, so
		# it is the only moment the icon scale's baseline can be read.
		_remember_base_pane_font_size(self.pane)
		if size is not None:
			_apply_pane_font_size(self.pane, size)
			_apply_zoom_scale(size)
