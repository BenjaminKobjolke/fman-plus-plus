"""Browser-like tabs per pane (upstream #34).

A tab is a saved state, not a second file list: switching stores the current
folder, cursor and selection in the pane's PaneTabs, then loads the target
tab's folder through the normal set_path so every listener and plugin keeps
seeing one pane with one location. See docs/functions/tabs.md.
"""
from core.commands.swap_panes import _restore
from core.commands.util import is_dir_checked
from fman import DirectoryPaneCommand, show_prompt
from fman.impl.pane_tabs import TabState
from fman.impl.view.pane_tab_bar import tab_label
from dataclasses import replace
from core.undo_history import TabCloseRecord, history

__all__ = [
	'NewTab', 'OpenInNewTab', 'CloseTab', 'NextTab', 'PreviousTab',
	'ReopenClosedTab', 'ActivateTab', 'RenameTab', 'ResetTabName'
]

class _TabCommand(DirectoryPaneCommand):
	@property
	def _tabs(self):
		return self.pane._widget.get_tabs()
	def _save_active(self):
		pane = self.pane
		self._tabs.set_active_state(TabState(
			pane.get_path(), pane.get_file_under_cursor(),
			tuple(pane.get_selected_files()), name=self._tabs.active.name
		))
	def _load_active(self):
		pane, state = self.pane, self._tabs.active
		pane._widget.sync_tab_bar()
		def callback():
			try:
				_restore(pane, state.selected_files, state.file_under_cursor)
			except ValueError:
				# The file under the cursor is gone since the tab was left.
				pass
		pane.set_path(state.location, callback)

class NewTab(_TabCommand):
	aliases = ('New tab',)
	def __call__(self):
		self._save_active()
		self._tabs.open_after_active(replace(self._tabs.active, name=None))
		self.pane._widget.sync_tab_bar()

class OpenInNewTab(_TabCommand):
	aliases = ('Open in new tab',)
	def __call__(self):
		url = self.pane.get_file_under_cursor()
		url_is_dir = url is not None and is_dir_checked(url)
		if url_is_dir is None:
			return
		self._save_active()
		if url_is_dir:
			self._tabs.open_after_active(TabState(url))
			self._load_active()
		else:
			self._tabs.open_after_active(replace(self._tabs.active, name=None))
			self.pane._widget.sync_tab_bar()

class CloseTab(_TabCommand):
	aliases = ('Close tab',)
	def __call__(self, index=None):
		tabs = self._tabs
		closes_active = index is None or index == tabs.active_index
		self._save_active()
		if not tabs.close(tabs.active_index if index is None else index):
			return
		closed = tabs.last_closed
		history.record(TabCloseRecord((closed.state.location,), self.pane, closed))
		if closes_active:
			self._load_active()
		else:
			self.pane._widget.sync_tab_bar()
	def is_visible(self):
		return self._tabs.count > 1

class NextTab(_TabCommand):
	aliases = ('Next tab',)
	_DELTA = 1
	def __call__(self):
		if self._tabs.count > 1:
			self._save_active()
			self._tabs.step(self._DELTA)
			self._load_active()
	def is_visible(self):
		return self._tabs.count > 1

class PreviousTab(NextTab):
	aliases = ('Previous tab',)
	_DELTA = -1

class ReopenClosedTab(_TabCommand):
	aliases = ('Reopen closed tab',)
	def __call__(self):
		self._save_active()
		if self._tabs.reopen():
			self._load_active()
	def is_visible(self):
		return self._tabs.has_closed

class ActivateTab(_TabCommand):
	"""Run by a click on a tab; needs an index, so not in the palette."""
	def __call__(self, index):
		if index != self._tabs.active_index:
			self._save_active()
			self._tabs.activate(index)
			self._load_active()
	def is_visible(self):
		return False

class RenameTab(_TabCommand):
	aliases = ('Rename tab',)
	def __call__(self, index=None):
		target = self._tabs.active_index if index is None else index
		text, ok = show_prompt(
			'Tab name (leave empty to show the folder name):',
			default=tab_label(self._tabs.tabs[target]), selection_start=0
		)
		if not ok:
			return
		self._tabs.rename(target, text)
		self.pane._widget.sync_tab_bar()

class ResetTabName(_TabCommand):
	aliases = ('Reset tab name',)
	def __call__(self):
		self._tabs.rename(self._tabs.active_index, None)
		self.pane._widget.sync_tab_bar()
	def is_visible(self):
		return self._tabs.active.name is not None
