from fbs_runtime.platform import is_mac, is_windows
from fman import OK
from fman import translate
from fman.localization_keys import COULD_NOT_READ, READY
from fman.impl.background import for_window
from fman.impl.glass import OFF, tint_alpha
from fman.impl.frameless_dialog import _MAX_SCREEN_SHARE, _MIN_TEXT_CHARS, \
	make_frameless, text_width_floor
from fman.impl.incognito import MARKER_TEXT
from fman.impl.in_window_dialog import Scrim, exec_in_window
from fman.impl.model import SortedFileSystemModel
from fman.impl.overwrite_dialog import OverwriteDialog
from fman.impl.pane_tabs import PaneTabs, TabState
from fman.impl.pane_status import PaneStatusLine, PaneStatusMode
from fman.impl.progress_dialog import ProgressDialog
from fman.impl.status_message_state import StatusMessageSnapshot, \
	StatusMessageState
from fman.impl.tool_windows import ToolWindows
from fman.impl.quicksearch import Quicksearch
from fman.impl.quicksearch_window import QuicksearchWindow
from fman.impl.prompt_popup import Prompt
from fman.impl.text_input_popup import TextInputPrompt
from fman.impl.util.qt import disable_window_animations_mac, Key_Escape, \
	NoFocus, Key_Backspace, DisplayRole, connect_once
from fman.impl.util.qt.wheel_zoom import CtrlWheelZoom
from fman.impl.util.qt.arrow_focus import ArrowKeyButtonFocus
from fman.impl.util.qt.thread import is_in_main_thread, run_in_main_thread
from fman.impl.view.active_pane_marker import ActivePaneMarker
from fman.impl.view.backgrounds import PAINTER, apply_chrome, glass_free_region, \
	paint_tab_bar_gaps, tinted
from fman.impl.view.location_bar import LocationBar
from fman.impl.view import FileListView, Layout
from fman.impl.view.pane_view_mode import PaneViewMode
from fman.impl.view.pane_tab_bar import install_tab_bar
from fman.impl.window_glass import apply_backdrop, effective_opacity, \
	glass_applies
from fman.impl import hidden_caption
from fman.url import as_human_readable, basename, splitscheme
from PyQt5.QtCore import pyqtSignal, QTimer, Qt, QEvent, QSize, QPoint, \
	QRect
from PyQt5 import sip
from PyQt5.QtGui import QKeySequence, QPainter, QPalette
from PyQt5.QtWidgets import QWidget, QMainWindow, QSplitter, QStatusBar, \
	QMessageBox, QLineEdit, QFileDialog, QLabel, QDialog, \
	QVBoxLayout, QSplitterHandle, QApplication, QFrame, QAction, QSizePolicy, \
	QDialogButtonBox, QSpacerItem, QScrollArea
from collections import deque, namedtuple
from time import time

import re

class Application(QApplication):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._main_window = None
		self.applicationStateChanged.connect(self._on_state_changed)
	def set_main_window(self, main_window):
		self._main_window = main_window
		# Ensure all other windows are closed as well when the main window
		# is closed. (This in particular closes windows opened by plugins.)
		main_window.closed.connect(self.quit)
	@run_in_main_thread
	def exit(self, returnCode=0):
		if self._main_window is not None:
			self._main_window.close()
		super().exit(returnCode)
	@run_in_main_thread
	def set_style_sheet(self, stylesheet):
		self.setStyleSheet(stylesheet)
	def _on_state_changed(self, new_state):
		if new_state == Qt.ApplicationActive:
			for pane in self._main_window.get_panes():
				pane.reload()

NETWORK_SCHEME = 'network://'
# `detail` is formatted with the elapsed seconds. The ticking number is the
# point: a message that never changes on an empty pane reads as a frozen app.
LoadingMessage = namedtuple('LoadingMessage', ('title', 'detail'))
LOADING_MESSAGE = LoadingMessage(
	'Loading…', 'Still reading this folder (%d s).'
)
LOADING_MESSAGE_NETWORK = LoadingMessage(
	'Searching network shares…',
	'Waiting for Windows to return the network browse list (%d s).\n'
	'A machine that is switched off or unreachable can hold this up.'
)
# Only show the indicator once a listing is visibly slow - without this, every
# local directory would flash it. Doubles as the redraw interval, so the
# elapsed seconds stay current.
LOADING_INDICATOR_DELAY_MS = 400

def format_loading_message(message, elapsed_secs):
	return '%s\n\n%s' % (message.title, message.detail % elapsed_secs)

class DirectoryPaneWidget(QWidget):

	location_changed = pyqtSignal(QWidget)
	location_bar_clicked = pyqtSignal(QWidget)
	location_bar_segment_clicked = pyqtSignal(QWidget, str)
	selection_changed = pyqtSignal(QWidget)

	def __init__(self, fs, null_location, parent, controller):
		super().__init__(parent)
		self._location_bar = LocationBar(self)
		self._model = SortedFileSystemModel(self, fs, null_location)
		self._model.file_renamed.connect(self._on_file_renamed)
		self._model.files_dropped.connect(self._on_files_dropped)
		self._file_view = FileListView(
			self, lambda *args: controller.on_context_menu(self, *args)
		)
		self._file_view.activated.connect(
			lambda: controller.on_activated(self)
		)
		self._file_view.setModel(self._model)
		self._connect_selection_changes()
		self._file_view.doubleClicked.connect(self._on_doubleclicked)
		self._file_view.key_press_event_filter = self._on_key_pressed
		self._wheel_zoom = CtrlWheelZoom(
			lambda delta: controller.on_zoom_step(self, delta)
		)
		self._file_view.wheel_event_filter = self._wheel_zoom.handle
		self._status_line = PaneStatusLine(self)
		self.setLayout(Layout(
			self._location_bar, self._file_view, self._status_line))
		self._tabs = PaneTabs(TabState(null_location))
		self._tab_bar = install_tab_bar(self, controller)
		self._active_marker = ActivePaneMarker(
			self, (self._location_bar, self._tab_bar)
		)
		self._view_mode = PaneViewMode(
			self, self._file_view, lambda: controller.on_activated(self),
			self._on_doubleclicked
		)
		self._location_bar.setFocusProxy(self._file_view)
		self.setFocusProxy(self._file_view)
		# The widget currently shown in place of the file list - a file
		# viewer, or whatever a plugin mounted. See impl/view/pane_mount.py.
		self._mounted_widget = None
		self._mounted_location = None
		self._controller = controller
		self._home_cursor = None
		self._callback_placed_cursor = False
		self._model.location_changed.connect(self._on_location_changed)
		self._model.location_loaded.connect(self._on_location_loaded)
		self._model.location_unavailable.connect(self._on_location_unavailable)
		self._location_bar.clicked.connect(
			lambda: self.location_bar_clicked.emit(self)
		)
		self._location_bar.segment_clicked.connect(
			lambda url: self.location_bar_segment_clicked.emit(self, url)
		)
		self._filter_bar = FilterBar(self, self._model, self._file_view)
		self._loading_message = LOADING_MESSAGE
		self._loading_started = 0.0
		self._loading_timer = QTimer(self)
		self._loading_timer.setInterval(LOADING_INDICATOR_DELAY_MS)
		self._loading_timer.timeout.connect(self._on_loading_timeout)
	def _connect_selection_changes(self):
		self._selection_timer = QTimer(self)
		self._selection_timer.setSingleShot(True)
		self._selection_timer.setInterval(100)
		self._selection_timer.timeout.connect(
			lambda: self.selection_changed.emit(self)
		)
		self._file_view.selectionModel().selectionChanged.connect(
			lambda *_: self._selection_timer.start()
		)
	def _connect_miller_selection_changes(self, view):
		view.selectionModel().selectionChanged.connect(
			lambda *_: self._selection_timer.start()
		)
	def set_icon_size(self, size):
		# An invalid QSize is how Qt is told to go back to its own
		# decorationSize, so size=None reads as "fman never asked".
		self._view_mode.set_icon_size(size)
	def set_scroll_margin(self, rows):
		self._file_view.set_scroll_margin(rows)
	def set_right_button_selection(self, enabled):
		self._file_view.set_right_button_selection(enabled)
	def set_drag_selection(self, enabled):
		self._file_view.set_drag_selection(enabled)
	def get_tabs(self) -> PaneTabs:
		return self._tabs
	@run_in_main_thread
	def set_tabs(self, tabs: PaneTabs) -> None:
		self._tabs = tabs
		self._tab_bar.sync(tabs)
	@run_in_main_thread
	def sync_tab_bar(self) -> None:
		self._tab_bar.sync(self._tabs)
	def set_clickable_path(self, enabled: bool) -> None:
		self._location_bar.set_clickable(enabled)
	def set_location_bar_visible(self, visible):
		if not visible and self._location_bar.hasFocus():
			self._file_view.setFocus()
		self._location_bar.setVisible(visible)
	def get_file_view(self):
		return self._view_mode.active_file_view()
	def is_compact_view(self):
		return self._view_mode.is_compact()
	def set_compact_view(self, on):
		self._view_mode.set_compact(on)
	def is_thumbnail_view(self):
		return self._view_mode.is_thumbnails()
	def set_thumbnail_view(self, on):
		self._view_mode.set_thumbnails(on)
	def is_miller_columns_view(self):
		return self._view_mode.is_miller_columns()
	@run_in_main_thread
	def set_miller_columns_view(self, on):
		# Session startup calls this from a worker thread.
		# Before switching: turning off shuts down the child columns' models.
		self._filter_bar.set_view(self._file_view)
		self._view_mode.set_miller_columns(on)
	@run_in_main_thread
	def get_miller_columns(self):
		return self._view_mode.miller_columns()
	@run_in_main_thread
	def restore_miller_columns(self, urls, active_index):
		# Call before the root folder is loaded: the hook waits for that load.
		self.set_miller_columns_view(True)
		view = self._view_mode.visible_view()
		connect_once(
			self._model.location_loaded,
			lambda _url: view.restore_columns(urls, active_index)
		)
	def set_miller_preview(self, enabled, settings=None):
		self._view_mode.set_miller_preview(enabled, settings)
	def set_miller_tab_switches_pane(self, enabled):
		self._view_mode.set_miller_tab_switches_pane(enabled)
	def other_pane_visible(self):
		# isHidden, not isVisible: a minimised window hides every pane.
		return any(
			pane is not self and not pane.isHidden()
			for pane in self.window.get_panes()
		)
	def set_thumbnail_settings(self, settings):
		self._view_mode.set_thumbnail_settings(settings)
	def set_file_list_style_sheet(self, css):
		self._view_mode.set_style_sheet(css)
	def set_backgrounds(self, backgrounds, pane_index, glass_alpha=None):
		# The seam the window talks to: nothing outside this class
		# reaches into _file_view. The location bar is chrome like the
		# column header and the status bar, so it clears the same way.
		self._view_mode.set_backgrounds(backgrounds, pane_index, glass_alpha)
		apply_chrome(self._location_bar, backgrounds, glass_alpha)
		apply_chrome(self._status_line, backgrounds, glass_alpha)
		apply_chrome(self._tab_bar, backgrounds, glass_alpha)
	def set_status_message(self, text, timeout_secs=None):
		self._status_line.set_status_message(text, timeout_secs)
	def set_idle_status_message(self, text):
		self._status_line.set_idle_text(text)
	def clear_status_message(self):
		self._status_line.clear_status_message()
	def set_status_line_visible(self, visible):
		self._status_line.set_status_line_visible(visible)
	def resizeEvent(self, e):
		super().resizeEvent(e)
		self._filter_bar.reposition()
	@run_in_main_thread
	def move_cursor_up(self, toggle_selection=False):
		self._view_mode.active_file_view().move_cursor_up(toggle_selection)
	@run_in_main_thread
	def move_cursor_down(self, toggle_selection=False):
		self._view_mode.active_file_view().move_cursor_down(toggle_selection)
	@run_in_main_thread
	def move_cursor_home(self, toggle_selection=False):
		self._view_mode.active_file_view().move_cursor_home(toggle_selection)
	@run_in_main_thread
	def move_cursor_end(self, toggle_selection=False):
		self._view_mode.active_file_view().move_cursor_end(toggle_selection)
	@run_in_main_thread
	def move_cursor_page_up(self, toggle_selection=False):
		self._view_mode.active_file_view().move_cursor_page_up(toggle_selection)
	@run_in_main_thread
	def move_cursor_page_down(self, toggle_selection=False):
		self._view_mode.active_file_view().move_cursor_page_down(toggle_selection)
	@run_in_main_thread
	def focus(self):
		self.setFocus()
	@run_in_main_thread
	def select_all(self):
		self._view_mode.active_file_view().selectAll()
	@run_in_main_thread
	def clear_selection(self):
		self._view_mode.active_file_view().clearSelection()
	@run_in_main_thread
	def toggle_selection(self, file_url):
		self._view_mode.active_file_view().toggle_selection(file_url)
	@run_in_main_thread
	def select(self, file_urls, ignore_errors=False):
		self._view_mode.active_file_view().select(file_urls, ignore_errors)
	@run_in_main_thread
	def deselect(self, file_urls, ignore_errors=False):
		self._view_mode.active_file_view().deselect(file_urls, ignore_errors)
	@run_in_main_thread
	def get_selected_files(self):
		return self._view_mode.active_file_view().get_selected_files()
	@run_in_main_thread
	def get_file_under_cursor(self):
		return self._view_mode.active_file_view().get_file_under_cursor()
	@run_in_main_thread
	def get_location(self):
		return self._view_mode.active_file_view().model().get_location()
	def shutdown(self):
		for view in self._view_mode.miller_child_columns():
			view.model().shutdown()
		self._model.shutdown()
	def set_location(
		self, url, sort_column='', ascending=True, callback=None, onerror=None
	):
		if self._view_mode.is_miller_columns():
			self._view_mode.visible_view().reset()
		self._callback_placed_cursor = False
		if callback is not None:
			callback = self._noting_cursor_placement(callback)
		self._model.set_location(url, sort_column, ascending, callback, onerror)
	def _noting_cursor_placement(self, callback):
		# The file view puts the cursor on the first row as soon as the rows are
		# in, before location_loaded. So only now can we tell who placed it.
		def result():
			before = self.get_file_under_cursor()
			callback()
			self._callback_placed_cursor = self.get_file_under_cursor() != before
		return result
	def reload(self):
		self._model.reload()
		for view in self._view_mode.miller_child_columns():
			view.model().reload()
	def reload_unless_pending(self):
		self._model.reload_unless_pending()
		for view in self._view_mode.miller_child_columns():
			view.model().reload_unless_pending()
	@run_in_main_thread
	def place_cursor_at(self, file_url):
		self._view_mode.active_file_view().place_cursor_at(file_url)
	@run_in_main_thread
	def edit_name(self, file_url, selection_start=0, selection_end=None):
		self._view_mode.active_file_view().edit_name(
			file_url, selection_start, selection_end
		)
	def create_miller_column(self, url, parent_view):
		model = SortedFileSystemModel(
			self, self._model._fs, self._model._null_location
		)
		for filter_ in self._model._filters:
			# The quick filter only applies to the column it was typed in.
			if filter_ != self._filter_bar._accepts:
				model.add_filter(filter_)
		model.set_dimmer(self._model._dimmer)
		model.set_shader(self._model._shader, self._model._shade_style)
		model.set_colorer(self._model._colorer)
		model.set_mix_dirs(self._model._mix_dirs)
		sort_columns = parent_view.model().get_columns()
		sort_index = parent_view.horizontalHeader().sortIndicatorSection()
		sort_column = (
			sort_columns[sort_index].get_qualified_name()
			if 0 <= sort_index < len(sort_columns) else ''
		)
		ascending = parent_view.horizontalHeader().sortIndicatorOrder() == \
			Qt.AscendingOrder
		# Not _on_location_changed / _on_location_loaded: those drive the
		# pane's location bar, quick filter and cursor, which belong to the
		# root folder and the active column. Listeners still hear of the load
		# so they can style the new column.
		model.location_loaded.connect(
			lambda _url: self.location_changed.emit(self)
		)
		model.location_unavailable.connect(self._on_location_unavailable)
		model.set_location(url, sort_column, ascending)
		view = FileListView(
			self, lambda *args: self._controller.on_context_menu(self, *args)
		)
		view.setModel(model)
		# set_location announced the sort order before the view was connected,
		# so the header would keep Qt's default arrow. Signals are blocked
		# because the header would otherwise re-sort the model.
		header = view.horizontalHeader()
		header.blockSignals(True)
		header.setSortIndicator(
			parent_view.horizontalHeader().sortIndicatorSection(),
			parent_view.horizontalHeader().sortIndicatorOrder()
		)
		header.blockSignals(False)
		view.setIconSize(self._file_view.iconSize())
		view.setStyleSheet(
			self._view_mode._style_sheet or self._file_view.styleSheet()
		)
		view.set_loading(getattr(self._file_view, '_loading_text', ''))
		view.key_press_event_filter = self._file_view.key_press_event_filter
		view.wheel_event_filter = self._file_view.wheel_event_filter
		view.set_backgrounds(
			getattr(self._file_view, '_backgrounds', ()),
			getattr(self._file_view, '_pane_index', 0),
			getattr(self._file_view, '_glass_alpha', None)
		)
		view.doubleClicked.connect(self._on_doubleclicked)
		# Activation reaches _on_miller_active_view_changed through
		# MillerColumnsView.active_view_changed, so it is not connected here.
		self._connect_miller_selection_changes(view)
		view.setFocusPolicy(self._file_view.focusPolicy())
		return view
	@run_in_main_thread
	def add_filter(self, filter_):
		self._model.add_filter(filter_)
		for view in self._view_mode.miller_child_columns():
			view.model().add_filter(filter_)
	@run_in_main_thread
	def set_dimmer(self, dimmer):
		self._model.set_dimmer(dimmer)
		for view in self._view_mode.miller_child_columns():
			view.model().set_dimmer(dimmer)
	@run_in_main_thread
	def set_file_shading(self, shader, style):
		self._model.set_shader(shader, style)
		for view in self._view_mode.miller_child_columns():
			view.model().set_shader(shader, style)
	@run_in_main_thread
	def set_file_coloring(self, colorer):
		self._model.set_colorer(colorer)
		for view in self._view_mode.miller_child_columns():
			view.model().set_colorer(colorer)
	@run_in_main_thread
	def set_mix_dirs(self, value):
		self._model.set_mix_dirs(value)
		for view in self._view_mode.miller_child_columns():
			view.model().set_mix_dirs(value)
	@run_in_main_thread
	def remove_filter(self, filter_):
		self._model.remove_filter(filter_)
		for view in self._view_mode.miller_child_columns():
			view.model().remove_filter(filter_)
	@property
	def window(self):
		return self.parentWidget().parentWidget()
	def get_columns(self):
		return [
			column.get_qualified_name() for column in
			self._view_mode.active_file_view().model().get_columns()
		]
	@run_in_main_thread
	def set_sort_column(self, column, ascending=True):
		column_index = self.get_columns().index(column)
		order = Qt.AscendingOrder if ascending else Qt.DescendingOrder
		self._view_mode.table_view().sortByColumn(column_index, order)
	@run_in_main_thread
	def get_sort_column(self):
		header = self._view_mode.table_view().horizontalHeader()
		column_index = header.sortIndicatorSection()
		column = self.get_columns()[column_index]
		ascending = header.sortIndicatorOrder() == Qt.AscendingOrder
		return column, ascending
	@run_in_main_thread
	def get_column_widths(self):
		return self._view_mode.table_view().get_dragged_widths()
	@run_in_main_thread
	def set_column_widths(self, column_widths):
		view = self._view_mode.table_view()
		view.set_dragged_widths(column_widths)
		view.resizeColumnsToContents()
	def _on_doubleclicked(self, index):
		self._controller.on_doubleclicked(self, index.model().url(index))
	def _on_miller_active_view_changed(self, view):
		self._filter_bar.set_view(view)
		self.setFocusProxy(view)
		self._location_bar.setFocusProxy(view)
		self._location_bar.set_location(view.model().get_location())
		self.location_changed.emit(self)
	def _on_key_pressed(self, event):
		if self._filter_bar.isVisible() and event.key() == Key_Backspace:
			self._filter_bar.handle_keypress(event)
			return True
		if self._controller.handle_shortcut(self, event):
			return True
		if self._filter_bar.handle_keypress(event):
			return True
		if self._controller.handle_nonexistent_shortcut(self, event):
			return True
		event.ignore()
		return False
	def _on_file_renamed(self, *args):
		self._controller.on_file_renamed(self, *args)
	def _on_files_dropped(self, *args):
		self._controller.on_files_dropped(self, *args)
	def _on_location_changed(self, url):
		self._filter_bar.close()
		self._location_bar.set_location(url)
		self._tabs.set_active_location(url)
		self.sync_tab_bar()
		if splitscheme(url)[0] == NETWORK_SCHEME:
			self._loading_message = LOADING_MESSAGE_NETWORK
		else:
			self._loading_message = LOADING_MESSAGE
		self._loading_started = time()
		self._loading_timer.start()
	def _on_loading_timeout(self):
		self._view_mode.set_loading(format_loading_message(
			self._loading_message, time() - self._loading_started
		))
	def _on_location_loaded(self, url):
		self._loading_timer.stop()
		self._view_mode.set_loading('')
		if not self.get_file_under_cursor():
			self.move_cursor_home()
		self._home_cursor = None if self._callback_placed_cursor \
			else self.get_file_under_cursor()
		self._callback_placed_cursor = False
		self._file_view.resizeColumnsToContents()
		self.location_changed.emit(self)
	def _on_location_unavailable(self, url, reason):
		self._loading_timer.stop()
		self._view_mode.set_loading('')
		message = translate(COULD_NOT_READ) % (
			as_human_readable(url), reason
		)
		self.window().show_alert(message)
	def get_home_cursor(self):
		return self._home_cursor

class FilterBar(QFrame):
	def __init__(self, parent, model, file_view):
		super().__init__(parent)
		self._model = model
		self._file_view = file_view
		self.setVisible(False)
		self._input = QLineEdit()
		self._input.textChanged.connect(self._on_text_changed)
		self.setFrameShape(QFrame.Box)
		self.setFrameShadow(QFrame.Raised)
		layout = QVBoxLayout()
		layout.addWidget(self._input)
		layout.setContentsMargins(0, 0, 0, 0)
		self.setLayout(layout)
		self.setFocusPolicy(NoFocus)
		self._input.setFocusPolicy(NoFocus)
		self._filter_re = re.compile('', re.I)
		self._model.add_filter(self._accepts)
		file_view.verticalScrollBar().rangeChanged.connect(
			self._on_scroll_range_changed
		)
	def event(self, e):
		result = super().event(e)
		# A free child: no parent layout resizes it when a zoomed font grows it.
		if e.type() == QEvent.LayoutRequest:
			self.adjustSize()
			self.reposition()
		return result
	def set_view(self, file_view):
		"""Filter the given column instead - in Miller columns, the active one."""
		if file_view is self._file_view:
			return
		self.close()
		self._model.remove_filter(self._accepts)
		self._file_view.verticalScrollBar().rangeChanged.disconnect(
			self._on_scroll_range_changed
		)
		self._file_view = file_view
		self._model = file_view.model()
		self._model.add_filter(self._accepts)
		file_view.verticalScrollBar().rangeChanged.connect(
			self._on_scroll_range_changed
		)
	def handle_keypress(self, event):
		if event.key() == Key_Escape:
			self.close()
			return True
		query_before = self._input.text()
		self._input.keyPressEvent(event)
		query = self._input.text()
		result = query != query_before
		# Prevent Arrow-Left/-Right from changing the cursor position:
		self._input.setCursorPosition(len(query))
		self.setVisible(bool(query))
		if result:
			self._select_row_with_prefix(query)
		return result
	def _select_row_with_prefix(self, query):
		query_lower = query.lower()
		m = self._model
		def has_required_prefix(index):
			return m.data(index, DisplayRole).lower().startswith(query_lower)
		curr = self._file_view.currentIndex()
		if curr.isValid() and has_required_prefix(curr):
			# We're already at a row with the required prefix. Nothing to do.
			return
		for i in range(m.rowCount()):
			idx = m.index(i, 0)
			if has_required_prefix(idx):
				self._file_view.setCurrentIndex(idx)
				break
	def close(self):
		self.hide()
		self._input.setText('')
	def reposition(self, scroll_bar_visible=None):
		padding = QSize(5, 5)
		pos = self.parent().size() - self.size() - padding
		scroll_bar = self._file_view.verticalScrollBar()
		if scroll_bar_visible is None:
			scroll_bar_visible = scroll_bar.isVisible()
		if scroll_bar_visible:
			pos -= QSize(scroll_bar.width(), 0)
		self.move(pos.width(), pos.height())
	def _on_scroll_range_changed(self, min_, max_):
		self.reposition(scroll_bar_visible=min_ or max_)
	def _on_text_changed(self, text):
		text_re = '.*'.join(map(re.escape, text.split('*')))
		self._filter_re = re.compile(text_re, re.I)
		self._model.sourceModel().update()
	def _accepts(self, url):
		return bool(self._filter_re.search(basename(url)))

OVERLAY_MARGIN = 20

def _overlay_pos(
	window_size, overlay_size, bottom_inset, dialog_rect=None,
	margin=OVERLAY_MARGIN
):
	"""
	Where to put an overlay: hugging the bottom right corner, `bottom_inset`
	pixels (the status bar, when it is shown) above the window's bottom edge.

	The tutorial's overlay used to be centered - right on top of the file list
	it was asking the user to navigate. Down here it is clear of the rows.

	`dialog_rect` is where an open dialog sits in the window, if any. The
	overlay only moves out of its way - to just above the dialog - when the two
	would actually overlap, so that opening the command palette does not make
	the overlay jump for no reason.
	"""
	x = max(window_size.width() - overlay_size.width() - margin, 0)
	y = window_size.height() - overlay_size.height() - bottom_inset - margin
	if dialog_rect is not None \
		and dialog_rect.intersects(QRect(QPoint(x, max(y, 0)), overlay_size)):
		# Raising the overlay would not help: dialogs are windows of their own.
		# Above the dialog, not merely at the top margin: the command palette is
		# centered and tall, so it covers the top right corner as well - which
		# is where the tutorial's bubble used to land on top of it.
		y = dialog_rect.top() - overlay_size.height() - margin
	# Clamping to 0 keeps the overlay's title and the beginning of its text on
	# screen - when it is taller than the window, and when a dialog leaves no
	# room above it either. The latter still overlaps; there is nowhere to go.
	return QPoint(x, max(y, 0))

class MainWindow(QMainWindow):

	shown = pyqtSignal()
	closed = pyqtSignal()
	before_dialog = pyqtSignal(QDialog)

	def __init__(
		self, app, help_menu_actions, theme, progress_bar_palette, fs,
		null_location
	):
		super().__init__()
		self._controller = None
		self._app = app
		self._theme = theme
		self._progress_bar_palette = progress_bar_palette
		self._fs = fs
		self._null_location = null_location
		self._panes = []
		self._file_list_icon_size = None
		self._quicksearch_width = None
		self._scroll_margin = 0
		self._right_button_selection = False
		self._drag_selection = True
		self._clickable_path = True
		self._pane_location_bars_visible = True
		self._backgrounds = ()
		# Window glass: the level asked for, the opacity asked for (shown
		# as 1.0 while glass applies - see window_glass.effective_opacity)
		# and the tint alpha while glass applies, else None.
		self._glass = OFF
		self._opacity = 1.0
		self._glass_alpha = None
		self._caption_hidden = False
		self._pane_status_mode = PaneStatusMode(True, True)
		self._pane_status_bar_owner = None
		self._pane_idle_status = {}
		self._focused_pane = None
		self._status_message_active = False
		self._status_message_state = StatusMessageState()
		self._status_history = deque(maxlen=20)
		self._splitter = Splitter(self)
		self.setCentralWidget(self._splitter)
		self._status_bar = QStatusBar(self)
		self._status_bar_text = QLabel(self._status_bar)
		# QLabel's minimum width follows its text, which can stop the window narrowing.
		self._status_bar_text.setMinimumWidth(1)
		self._status_bar_text.setOpenExternalLinks(True)
		self._status_bar.addWidget(self._status_bar_text)
		self._incognito_marker = QLabel(MARKER_TEXT, self._status_bar)
		self._incognito_marker.hide()
		self._status_bar.addPermanentWidget(self._incognito_marker)
		self._tool_windows = ToolWindows(self._status_bar)
		from fman.impl.transfer_queue import TransferQueue
		from fman.impl.transfer_queue_window import (
			TransferQueueButton, TransferQueueWindow,
		)
		self._transfer_queue = TransferQueue()
		self._transfer_queue_window = None
		self._transfer_queue_window_class = TransferQueueWindow
		self._transfer_queue_button = TransferQueueButton(
			self._status_bar, self._transfer_queue, self.show_transfer_queue,
			self.show_status_message)
		self._status_bar.setSizeGripEnabled(False)
		self.setStatusBar(self._status_bar)
		self._timer = QTimer(self)
		self._timer.timeout.connect(self.clear_status_message)
		self._timer.setSingleShot(True)
		self._dialog = None
		self._quicksearch_handoff = None
		self._help_menu = None
		self._framed_geometry = None
		self._init_help_menu(help_menu_actions)
	def set_controller(self, controller):
		self._controller = controller
	def set_progress_bar_palette(self, palette):
		# Each ProgressDialog reads this when it is created, so switching
		# theme (fman.impl.themes) recolors the next one without a restart.
		self._progress_bar_palette = palette
	def set_file_list_icon_size(self, size):
		# Remembered as well as applied: add_pane hands it to panes opened
		# after the switch, which would otherwise stay at Qt's default.
		# size=None means "don't touch it" - see themes.DEFAULT_ICON_SIZE.
		self._file_list_icon_size = size
		for pane in self._panes:
			pane.set_icon_size(size)
	def set_quicksearch_width(self, store):
		self._quicksearch_width = store
	def set_scroll_margin(self, rows):
		self._scroll_margin = rows
		for pane in self._panes:
			pane.set_scroll_margin(rows)
	def set_right_button_selection(self, enabled):
		self._right_button_selection = enabled
		for pane in self._panes:
			pane.set_right_button_selection(enabled)
	def set_drag_selection(self, enabled):
		self._drag_selection = enabled
		for pane in self._panes:
			pane.set_drag_selection(enabled)
	def set_clickable_path(self, enabled: bool) -> None:
		self._clickable_path = enabled
		for pane in self._panes:
			pane.set_clickable_path(enabled)
	@run_in_main_thread
	def set_pane_location_bars_visible(self, visible):
		self._pane_location_bars_visible = visible
		for pane in self._panes:
			pane.set_location_bar_visible(visible)
	@run_in_main_thread
	def set_backgrounds(self, backgrounds):
		# Remembered as well as applied, for the same reason as the icon
		# size above - and for one more: at startup this runs before the
		# session has opened a single pane.
		self._backgrounds = backgrounds
		self._apply_backgrounds()
	def _apply_backgrounds(self):
		apply_chrome(self._status_bar, self._backgrounds, self._glass_alpha)
		for index, pane in enumerate(self._panes):
			pane.set_backgrounds(self._backgrounds, index, self._glass_alpha)
		self.update()
	@run_in_main_thread
	def set_opacity(self, opacity):
		# Remembered as asked: glass shows the window at 1.0, and switching
		# glass off brings this value back.
		self._opacity = opacity
		self.setWindowOpacity(self._effective_opacity())
	def _effective_opacity(self):
		return effective_opacity(
			self._glass, self._opacity, self.is_title_bar_visible()
		)
	@run_in_main_thread
	def set_glass(self, level):
		self._glass = level
		if self._set_translucent(self.is_title_bar_visible()) and \
				self.testAttribute(Qt.WA_WState_Created):
			# Qt reads WA_TranslucentBackground only when it creates the
			# native window, so switching it needs a new one.
			was_visible = self.isVisible()
			geometry = self.geometry()
			self.hide()
			self.destroy()
			if was_visible:
				self._show_restored(geometry)
		self._apply_glass()
	def _set_translucent(self, title_bar_visible):
		# Returns whether it changed: the native window must then be recreated.
		translucent = glass_applies(self._glass, title_bar_visible)
		if translucent == self.testAttribute(Qt.WA_TranslucentBackground):
			return False
		self.setAttribute(Qt.WA_TranslucentBackground, translucent)
		# Setting the attribute on also sets this one; clearing it does not.
		self.setAttribute(Qt.WA_NoSystemBackground, translucent)
		return True
	def _apply_glass(self):
		translucent = self.testAttribute(Qt.WA_TranslucentBackground)
		self._glass_alpha = tint_alpha(self._glass) if translucent else None
		self._apply_backgrounds()
		self.setWindowOpacity(self._effective_opacity())
		if self.isVisible():
			self._apply_backdrop()
	def _apply_backdrop(self):
		# Needs the native window to exist, so it runs after show() too
		# (see showEvent). A new native window starts without a backdrop,
		# which is how glass is switched off.
		if self.testAttribute(Qt.WA_TranslucentBackground):
			dark = self.palette().color(QPalette.Window).lightness() < 128
			apply_backdrop(self, True, dark)
	def nativeEvent(self, event_type, message):
		if is_windows() and self._caption_hidden:
			result = hidden_caption.handle_native_event(message)
			if result is not None:
				return True, result
		return super().nativeEvent(event_type, message)
	def _show_restored(self, geometry):
		# After the native window was recreated, which forgets the frame
		# position and - on Windows - the layered bit behind
		# setWindowOpacity.
		self.setGeometry(geometry)
		self.setWindowOpacity(self._effective_opacity())
		self.show()
		self.activateWindow()
	def paintEvent(self, event):
		super().paintEvent(event)
		backgrounds = for_window(self._backgrounds)
		if not backgrounds and self._glass_alpha is None:
			return
		# Over QMainWindow's own fill but under its children, which
		# is where a background belongs. The panes, the header and
		# status bar let it through once their background flags are applied.
		painter = QPainter(self)
		if self._glass_alpha is not None:
			paint_tab_bar_gaps(painter, self)
			painter.setClipRegion(glass_free_region(self))
			painter.fillRect(self.rect(), tinted(
				self.palette().color(QPalette.Window), self._glass_alpha
			))
		PAINTER.paint(painter, self.rect(), backgrounds)
	def _init_help_menu(self, help_menu_actions):
		if not help_menu_actions:
			return
		help_menu_text = 'Help'
		if is_mac():
				# On OS X, any menu named "Help" has the "Spotlight search for
				# Help" bar displayed in it. We don't need or want this. Add an
				# invisible character to fool OS X into not treating it as
				# "Help" (' ' doesn't work):
				help_menu_text += '\u2063'
		help_menu = self._help_menu = self.menuBar().addMenu(help_menu_text)
		actions = []
		for action_name, shortcut, handler in help_menu_actions:
			action = QAction(action_name, help_menu)
			action.triggered.connect(handler)
			help_menu.addAction(action)
			actions.append(action)
		# On at least Mac, pressing a shortcut from a menu briefly highlights
		# the menu. We don't want this - especially for the Command Palette.
		# We therefore only enable the shortcuts when the menu is open:
		def enable_shortcuts():
			for i, (_, shortcut, _) in enumerate(help_menu_actions):
				if shortcut:
					actions[i].setShortcut(QKeySequence(shortcut))
		help_menu.aboutToShow.connect(enable_shortcuts)
		def disable_shortcuts():
			for action in actions:
				action.setShortcut(QKeySequence())
		help_menu.aboutToHide.connect(disable_shortcuts)
	@run_in_main_thread
	def show_alert(
		self, text, buttons=OK, default_button=OK, allow_escape=True,
		button_texts=None
	):
		alert = MessageBox(self, allow_escape)
		# API users might pass arbitrary objects as text when trying to
		# debug, eg. exception instances. Convert to str(...) to allow for
		# this:
		alert.setText(str(text))
		alert.setStandardButtons(buttons)
		for button, label in (button_texts or {}).items():
			alert.button(button).setText(label)
		alert.setDefaultButton(default_button)
		return self.exec_dialog(alert)
	@run_in_main_thread
	def show_overwrite_dialog(self, text, details):
		dialog = OverwriteDialog(self, text, details)
		self.exec_dialog(dialog)
		return dialog.choice
	@run_in_main_thread
	def show_file_open_dialog(self, caption, dir_path, filter_text):
		# Let API users pass arbitrary objects by converting with str(...):
		return QFileDialog.getOpenFileName(
			self, str(caption), str(dir_path), str(filter_text)
		)[0]
	@run_in_main_thread
	def show_prompt(
		self, text, default='', selection_start=0, selection_end=None,
		get_completions=None, password=False
	):
		# Kept for plugins that unpack (text, accepted); upstream #260.
		result = self.show_input(
			text, default=default, selection_start=selection_start,
			selection_end=selection_end, get_completions=get_completions,
			password=password
		)
		if result is None:
			return '', False
		return result, True
	@run_in_main_thread
	def show_input(
		self, text, default='', selection_start=0, selection_end=None,
		get_completions=None, password=False
	):
		# Let API users pass arbitrary objects by converting str(text):
		text_str = str(text)
		css = self._theme.get_quicksearch_item_css()
		dialog = Prompt(
			self, self._app, css, text_str, default, selection_start,
			selection_end, get_completions=get_completions, password=password
		)
		result = self.exec_dialog(dialog)
		if result:
			return dialog.textValue()
		return None
	@run_in_main_thread
	def show_text_input(self, text, default=''):
		dialog = TextInputPrompt(self, str(text), default)
		if self.exec_dialog(dialog):
			return dialog.textValue()
		return None
	@run_in_main_thread
	def show_quicksearch(
		self, get_items, get_tab_completion=None, query='', item=0,
		alt_accept=False, set_refresh=None, title='', exit_keys=None,
		query_exit=None, select_from=0, get_progress=None
	):
		css = self._theme.get_quicksearch_item_css()
		dialog = Quicksearch(
			self, self._app, css, get_items, get_tab_completion, query, item,
			alt_accept, width_store=self._quicksearch_width, title=title,
			exit_keys=exit_keys, query_exit=query_exit,
			select_from=select_from, get_progress=get_progress
		)
		if set_refresh is not None:
			set_refresh(dialog.request_refresh)
		self.exec_dialog(dialog)
		return dialog.get_result()
	def show_quicksearch_window(
		self, get_items, title, query='', item=0, alt_accept=False,
		set_refresh=None
	):
		if is_in_main_thread():
			raise RuntimeError(
				'show_quicksearch_window(...) would block the main thread.')
		window = self._open_quicksearch_window(
			get_items, title, query, item, alt_accept, set_refresh)
		if window is not None:
			# Only the calling command waits. The panes stay usable meanwhile.
			window.closed.wait()
			return window.get_result()
		return None
	@run_in_main_thread
	def _open_quicksearch_window(
		self, get_items, title, query, item, alt_accept, set_refresh
	):
		if QuicksearchWindow.bring_back(self, title):
			return None
		window = QuicksearchWindow(
			self, self._app, self._theme.get_quicksearch_item_css(), get_items,
			title, query, item, alt_accept, self._quicksearch_width
		)
		if set_refresh is not None:
			set_refresh(window.request_refresh)
		self._match_title_bar(window)
		window.open_over(self)
		return window
	def _match_title_bar(self, dialog):
		# Dialogs that are always frameless, e.g. Quicksearch, keep their look.
		if not self.is_title_bar_visible() and \
				not dialog.windowFlags() & Qt.FramelessWindowHint:
			make_frameless(dialog)
	@run_in_main_thread
	def create_progress_dialog(self, title, task_size, options):
		dialog = ProgressDialog(
			self, title, task_size, self._progress_bar_palette, options,
			self._tool_windows
		)
		self._match_title_bar(dialog)
		return dialog
	def get_tool_windows(self):
		return self._tool_windows
	@run_in_main_thread
	def focus_next_tool_window(self, after=None):
		windows = self.findChildren((ProgressDialog, QuicksearchWindow))
		dialogs = [w for w in windows if w.isVisible() and not w.isModal()]
		if after is not None:
			dialogs = dialogs[dialogs.index(after) + 1:]
		if not dialogs:
			return False
		dialogs[0].raise_()
		dialogs[0].activateWindow()
		return True
	def focus_after_tool_window(self, dialog):
		if not self.focus_next_tool_window(after=dialog):
			self.focus_first_pane()
	def focus_first_pane(self):
		self.raise_()
		self.activateWindow()
		next(pane for pane in self._panes if pane.isVisible()).focus()
	def get_transfer_queue(self):
		return self._transfer_queue
	@run_in_main_thread
	def show_transfer_queue(self):
		if self._transfer_queue_window is None:
			self._transfer_queue_window = self._transfer_queue_window_class(
				self, self._transfer_queue)
		self._transfer_queue_window.show_queue()
	def get_open_dialog(self):
		return self._dialog
	@run_in_main_thread
	def exec_dialog(self, dialog):
		if not isinstance(dialog, Quicksearch):
			self.end_quicksearch_handoff()
		self._dialog = dialog
		try:
			self.before_dialog.emit(dialog)
			dialog.moveToThread(self._app.thread())
			if QApplication.activeModalWidget() is None:
				handoff = self._quicksearch_handoff if isinstance(
					dialog, Quicksearch
				) else None
				self._quicksearch_handoff = None
				result, new_handoff = exec_in_window(dialog, self, handoff)
				self._quicksearch_handoff = new_handoff
				return result
			dialog.setParent(self)
			make_frameless(dialog)
			# Embedded dialogs share the window's opacity. Top-level dialogs
			# remain fully opaque to keep prompts and progress readable.
			if is_mac():
				disable_window_animations_mac(dialog)
			# ProgressDialog is excluded: a copy can run for minutes, and dimming
			# the window for that long is worse than the contrast it buys.
			scrim = None if isinstance(dialog, ProgressDialog) else Scrim(self)
			if scrim:
				scrim.show()
			try:
				return dialog.exec()
			finally:
				if scrim:
					scrim.close()
		finally:
			self._dialog = None
			# A finished child is re-polished on every app-wide stylesheet change.
			# The next palette needs a handed-off Quicksearch's position.
			if self._quicksearch_handoff is None or \
				self._quicksearch_handoff.dialog is not dialog:
				dialog.deleteLater()
	@run_in_main_thread
	def end_quicksearch_handoff(self):
		handoff = self._quicksearch_handoff
		if handoff is None:
			return
		self._quicksearch_handoff = None
		dialog = handoff.dialog
		if not sip.isdeleted(dialog):
			dialog.close_for_switch()
			dialog.removeEventFilter(handoff.resize_filter)
			dialog.deleteLater()
		self.removeEventFilter(handoff.resize_filter)
		handoff.scrim.close()
		if handoff.previous_focus is not None and not sip.isdeleted(
			handoff.previous_focus
		):
			handoff.previous_focus.setFocus()
	@run_in_main_thread
	def show_status_message(self, text, timeout_secs=None):
		self._status_history.append(text)
		self._status_message_state.show(text)
		self._status_message_active = True
		self._status_bar_text.setText(text)
		self._pane_status_bar_owner = None
		if timeout_secs:
			self._timer.start(int(timeout_secs * 1000))
		else:
			self._timer.stop()
	@run_in_main_thread
	def get_status_snapshot(self) -> StatusMessageSnapshot:
		return self._status_message_state.snapshot(
			current_text=self._status_bar_text.text(),
			active=self._status_message_active,
			display_visible=(
				self._status_bar_text.isVisible() and
				self._status_bar.isVisible() and self.isVisible() and
				not self.isMinimized()
			),
		)
	def get_status_history(self):
		return list(self._status_history)
	@run_in_main_thread
	def set_incognito_marker_visible(self, visible):
		self._incognito_marker.setVisible(visible)
	@run_in_main_thread
	def clear_status_message(self):
		self._timer.stop()
		self._pane_status_bar_owner = None
		self._status_message_active = False
		self._show_idle_status_bar()
	def _show_idle_status_bar(self):
		if self._status_message_active:
			return
		text = self._pane_idle_status.get(self._focused_pane, '')
		self._status_bar_text.setText(text or translate(READY))
	@run_in_main_thread
	def set_pane_status_mode(self, mode):
		self._pane_status_mode = mode
		for pane in self._panes:
			pane.set_status_line_visible(mode.lines_visible)
	@run_in_main_thread
	def show_pane_status_message(self, pane, text, timeout_secs=None):
		pane.set_status_message(text, timeout_secs)
		if self._pane_status_mode.copies_to_status_bar:
			self.show_status_message(text, timeout_secs)
			self._pane_status_bar_owner = pane
	@run_in_main_thread
	def set_pane_idle_status(self, pane, text, pane_line=True, status_bar=False):
		pane.set_idle_status_message(text if pane_line else '')
		if status_bar:
			self._pane_idle_status[pane] = text
		else:
			self._pane_idle_status.pop(pane, None)
		if pane.hasFocus():
			self._focused_pane = pane
		self._show_idle_status_bar()
	@run_in_main_thread
	def clear_pane_status_message(self, pane):
		pane.clear_status_message()
		if self._pane_status_bar_owner is pane:
			self.clear_status_message()
	@run_in_main_thread
	def add_pane(self):
		result = DirectoryPaneWidget(
			self._fs, self._null_location, self._splitter, self._controller
		)
		result.set_icon_size(self._file_list_icon_size)
		result.set_scroll_margin(self._scroll_margin)
		result.set_right_button_selection(self._right_button_selection)
		result.set_drag_selection(self._drag_selection)
		result.set_clickable_path(self._clickable_path)
		result.set_location_bar_visible(self._pane_location_bars_visible)
		result.set_status_line_visible(self._pane_status_mode.lines_visible)
		self._panes.append(result)
		# After the append, because the pane's own index is what decides
		# which of the theme's images belong to it.
		result.set_backgrounds(
			self._backgrounds, len(self._panes) - 1, self._glass_alpha
		)
		self._splitter.addWidget(result)
		return result
	def get_panes(self):
		return self._panes
	@run_in_main_thread
	def get_pane_widths(self) -> list[int]:
		return self._splitter.sizes()
	@run_in_main_thread
	def set_pane_widths(self, widths: list[int]) -> None:
		self._splitter.setSizes(widths)
	@run_in_main_thread
	def remove_pane(self, pane_widget):
		self._panes.remove(pane_widget)
		pane_widget.shutdown()
		pane_widget.setParent(None)
		pane_widget.deleteLater()
		for index, pane in enumerate(self._panes):
			pane.set_backgrounds(self._backgrounds, index, self._glass_alpha)
		self.update()
	@run_in_main_thread
	def minimize(self):
		self.setWindowState(Qt.WindowMinimized)
	@run_in_main_thread
	def center_on_screen(self):
		# The screen the window is on, not the primary one: on two monitors,
		# "center" that teleports the window to the other screen is not what
		# anyone means. frameGeometry, not geometry, because the title bar and
		# border are part of what the user sees as the window;
		# availableGeometry, not geometry, because the taskbar is not.
		handle = self.windowHandle()
		screen = handle.screen() if handle else self._app.primaryScreen()
		frame = self.frameGeometry()
		frame.moveCenter(screen.availableGeometry().center())
		self.move(frame.topLeft())
	def is_title_bar_visible(self):
		if is_windows():
			return not self._caption_hidden
		return not self.windowFlags() & Qt.FramelessWindowHint
	@run_in_main_thread
	def set_title_bar_visible(self, visible):
		if visible == self.is_title_bar_visible():
			return
		if is_windows():
			self._caption_hidden = not visible
			if self.testAttribute(Qt.WA_WState_Created):
				hidden_caption.refresh_frame(int(self.winId()))
			self._apply_glass()
			if self.isVisible():
				self.activateWindow()
			return
		# setWindowFlags recreates the native window, which hides it and
		# forgets both the frame position and - on Windows - the layered bit
		# behind setWindowOpacity. Restore all three. None of it applies
		# before show(), which is how startup gets here without a flash.
		# See fman.impl.window_chrome. Glass is decided again: a frameless
		# window is layered and gets no backdrop.
		was_visible = self.isVisible()
		# Keep the space on screen, not the client area: dropping the title bar
		# lets the client area grow over the frame it loses (geometry ->
		# frameGeometry), and putting the bar back restores the framed geometry
		# from before, so the window ends up exactly the size it started at.
		geometry = self.geometry()
		if was_visible:
			if visible:
				geometry = self._framed_geometry or geometry
			else:
				self._framed_geometry = geometry
				geometry = self.frameGeometry()
		# Before the flag: its recreate is what applies the translucency.
		self._set_translucent(visible)
		self.setWindowFlag(Qt.FramelessWindowHint, not visible)
		self._apply_glass()
		if was_visible:
			self._show_restored(geometry)
	@run_in_main_thread
	def set_status_bar_visible(self, visible):
		# An ordinary child widget, unlike the other two bars: no window flags,
		# no native menu. QMainWindow's layout gives the row to the central
		# widget when it is hidden, so the panes grow into it and the window
		# keeps its size. See fman.impl.window_chrome.
		self._status_bar.setVisible(visible)
	@run_in_main_thread
	def set_menu_bar_visible(self, visible):
		# Hides the Help menu, not the bar around it. Hiding the QMenuBar
		# achieves nothing either way: off Mac it holds no actions (and
		# menuBar() would create that empty bar here just to hide it), and on
		# Mac it is the native system bar, which ignores setVisible. What Qt
		# does propagate to the native bar is the menu's own QAction.
		# See fman.impl.window_chrome.
		if self._help_menu is None:
			return
		self._help_menu.menuAction().setVisible(visible)
	def showEvent(self, *args):
		super().showEvent(*args)
		if is_windows() and self._caption_hidden:
			hidden_caption.refresh_frame(int(self.winId()))
		self._apply_backdrop()
		# singleShot after 50 ms (not 0) ensures that the window is already
		# fully visible. Any alerts we show in response to .shown are then
		# placed correctly over the center of the window.
		# A child timer dies with the window; the static singleShot would still
		# emit on a deleted window and abort the process.
		timer = QTimer(self)
		timer.setSingleShot(True)
		timer.timeout.connect(self.shown)
		timer.timeout.connect(timer.deleteLater)
		timer.start(50)
	def closeEvent(self, _):
		if self._dialog is not None and not self._dialog.isWindow():
			self._dialog.reject()
		self.closed.emit()
	@run_in_main_thread
	def show_overlay(self, overlay):
		overlay.resize(overlay.sizeHint())
		self._position_overlay(overlay)
		overlay.show()
		# Above the Scrim, which is raised over the window while a dialog is
		# open - the tour's instructions are needed most at exactly that moment.
		overlay.raise_()
	def _position_overlay(self, overlay):
		bottom_inset = \
			self._status_bar.height() if self._status_bar.isVisible() else 0
		overlay.move(_overlay_pos(
			self.size(), overlay.size(), bottom_inset, self._dialog_rect()
		))
	def _dialog_rect(self):
		"""
		Where the open dialog (command palette, GoTo, ...) sits in this
		window's coordinates, or None if no dialog is open.
		"""
		if self._dialog is None:
			return None
		if not self._dialog.isWindow():
			return self._dialog.geometry()
		geometry = self._dialog.frameGeometry()
		return QRect(self.mapFromGlobal(geometry.topLeft()), geometry.size())
	def saveState(self, version=0):
		self_state = super().saveState(version)
		splitter_state = self._splitter.saveState()
		return self_state + splitter_state + bytes([len(self_state)])
	def restoreState(self, state, version=0):
		self_state_len = state[-1]
		if not super().restoreState(state[0:self_state_len], version):
			return False
		self._splitter.restoreState(state[self_state_len:-1])
		return True
	def focusNextPrevChild(self, next):
		# Returning False here lets us receive Tab in keyPressEvent(...).
		# This in turn lets us define our own key binding for the Tab key.
		return False

class MessageBox(QMessageBox):

	shown = pyqtSignal()

	# Width floor for the message text, in characters. Wide enough that a short
	# sentence is not broken up, narrow enough that a one-line message does not
	# produce a comically wide box.
	_MIN_TEXT_CHARS = _MIN_TEXT_CHARS
	# Never claim more than this share of the screen, so the floor cannot push
	# the box off-screen under a large theme font.
	_MAX_SCREEN_SHARE = _MAX_SCREEN_SHARE
	_MAX_TEXT_HEIGHT_SCREEN_SHARE = .8
	# QMessageBoxPrivate::updateSize() wraps the text of boxes wider than this,
	# or less on small screens.
	_QT_WRAP_WIDTH = 500

	def __init__(self, parent, allow_escape=True):
		super().__init__(parent)
		self._allow_escape = allow_escape
		self._width_floor_applied = False
		self._arrow_key_button_focus = None
	def _apply_layout_fixes(self):
		"""
		Give the message text a minimum width, and left-align it when it spans
		several lines.

		Without a floor, QMessageBox sizes itself purely from its label. Once the
		text is wide relative to the screen - which happens readily under a theme
		with a large font - Qt turns on word wrap and clamps the label, so even
		text that already contains explicit newlines is re-wrapped into a tall,
		narrow column that can run off the bottom of the screen.

		The floor is a spacer in the last layout row rather than a min-width in
		styles.qss: a stylesheet min-width pins the box to exactly that width for
		every message, so longer text is cut off (see the comment on
		`QMessageBox QLabel` there). A spacer only raises the minimum, leaving the
		box free to grow with its content.
		"""
		label = self.findChild(QLabel, 'qt_msgbox_label')
		if label is None:
			return
		# Centered text lines up with the centered buttons and suits a one-line
		# message, but reads poorly once it is a paragraph. Set here rather than
		# in styles.qss: a stylesheet `qproperty-alignment` is re-applied on every
		# polish, which silently undid this.
		if '\n' in self.text():
			label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
		else:
			label.setAlignment(Qt.AlignCenter)
		if not self._width_floor_applied:
			self._width_floor_applied = True
			width = text_width_floor(label)
			layout = self.layout()
			layout.addItem(
				QSpacerItem(width, 0, QSizePolicy.Minimum, QSizePolicy.Fixed),
				layout.rowCount(), 0, 1, layout.columnCount()
			)
		self._make_text_scrollable(label)
	def _make_text_scrollable(self, label):
		layout = self.layout()
		parent = label.parentWidget()
		while parent is not None and parent is not self:
			if isinstance(parent, QScrollArea):
				scroll_area = parent
				break
			parent = parent.parentWidget()
		else:
			index = layout.indexOf(label)
			row, column, row_span, column_span = layout.getItemPosition(index)
			scroll_area = QScrollArea(self)
			scroll_area.setFrameShape(QFrame.NoFrame)
			scroll_area.setWidgetResizable(True)
			layout.removeWidget(label)
			scroll_area.setWidget(label)
			layout.addWidget(scroll_area, row, column, row_span, column_span)
		scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
		scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
		screen = self.screen() or QApplication.primaryScreen()
		# Once the label is inside a scroll area, QMessageBox no longer uses
		# its preferred width. Reserve room for it, within the screen cap.
		width_cap = int(screen.availableGeometry().width() * self._MAX_SCREEN_SHARE)
		text_width = label.sizeHint().width()
		# Qt may have wrapped the label already. A minimum width below Qt's wrap
		# limit must hold the unwrapped text, because Qt then stops wrapping it.
		label.setWordWrap(False)
		text_width = min(
			label.sizeHint().width(), max(text_width, self._QT_WRAP_WIDTH))
		scroll_area.setMinimumWidth(min(text_width, width_cap))
		if text_width > width_cap:
			label.setWordWrap(True)
		available_height = screen.availableGeometry().height()
		parent = self.parentWidget()
		main_window = parent.window() if parent is not None else None
		if isinstance(main_window, QMainWindow) and main_window.height() > 0:
			available_height = min(available_height, main_window.height())
		scroll_area.setMaximumHeight(
			int(available_height * self._MAX_TEXT_HEIGHT_SCREEN_SHARE)
		)
		self._update_text_scroll_area_height(label, scroll_area)
	def _update_text_scroll_area_height(self, label, scroll_area):
		# QScrollArea does not give QMessageBox height-for-width, so its tiny
		# minimum would otherwise clip even short messages.
		cap = scroll_area.maximumHeight()
		label_width = max(scroll_area.viewport().width(), scroll_area.minimumWidth())
		if label_width <= 0:
			return
		# Qt's own updateSize can turn wrapping off again during showEvent.
		if label.sizeHint().width() > label_width:
			label.setWordWrap(True)
		if label.hasHeightForWidth():
			content_height = label.heightForWidth(label_width)
		else:
			content_height = label.sizeHint().height()
		margins = (
			scroll_area.contentsMargins(),
			scroll_area.viewport().contentsMargins()
		)
		content_height += sum(margins_item.top() + margins_item.bottom()
			for margins_item in margins) + 2 * scroll_area.frameWidth()
		if content_height > cap:
			scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
			scroll_area.setMinimumHeight(cap)
		else:
			scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
			scroll_area.setMinimumHeight(content_height)
		# QMessageBox may already have fixed its size using the one-line
		# label. Grow the dialog when the measured wrapped text needs more room.
		layout = self.layout()
		layout.invalidate()
		needed = layout.minimumSize().height()
		if self.height() < needed:
			self.setFixedHeight(needed)
	def _fit_buttons(self):
		"""Qt's updateSize caps the box width, which can squeeze its buttons."""
		button_box = self.findChild(QDialogButtonBox)
		if button_box is None:
			return
		margins = self.layout().contentsMargins()
		needed = button_box.minimumSizeHint().width() + margins.left() + \
			margins.right()
		if self.width() < needed:
			screen = self.screen() or QApplication.primaryScreen()
			self.setFixedWidth(min(needed, screen.availableGeometry().width()))
	def setStandardButtons(self, buttons):
		super().setStandardButtons(buttons)
		if is_mac():
			# The shortcut keys don't work out of the box on Mac, even though
			# they are displayed by our theme. (The standard macOS theme does
			# not display them.) The code below ensures that they work.
			# We do have to perform these steps _here_ because self.button(...)
			# returns None when called from the constructor.
			for button, shortcut in (
				(self.Yes, Qt.Key_Y), (self.No, Qt.Key_N),
				(self.YesToAll, Qt.Key_A), (self.NoToAll, Qt.Key_O)
			):
				if buttons & button:
					self.button(button).setShortcut(
						QKeySequence(Qt.CTRL + shortcut)
					)
	def keyPressEvent(self, event):
		if self._allow_escape or event.key() != Key_Escape:
			super().keyPressEvent(event)
	def showEvent(self, event):
		# Before super(), so the box is laid out at its final size rather than
		# resizing once it is already on screen.
		self._apply_layout_fixes()
		super().showEvent(event)
		label = self.findChild(QLabel, 'qt_msgbox_label')
		scroll_area = self._scroll_area_of(label) if label is not None else None
		if scroll_area is not None:
			QTimer.singleShot(
				0,
				lambda: self._update_text_scroll_area_height(label, scroll_area)
			)
		self._fit_buttons()
		buttons = self.buttons()
		if buttons:
			if self._arrow_key_button_focus is None:
				self._arrow_key_button_focus = ArrowKeyButtonFocus(
					lambda: sorted(self.buttons(), key=lambda button: button.x())
				)
			for button in buttons:
				button.installEventFilter(self._arrow_key_button_focus)
			self.setFocusProxy(
				self.defaultButton() or
				sorted(buttons, key=lambda button: button.x())[0]
			)
		self.shown.emit()
	def _scroll_area_of(self, label):
		parent = label.parentWidget()
		while parent is not None and parent is not self:
			if isinstance(parent, QScrollArea):
				return parent
			parent = parent.parentWidget()
		return None
	def event(self, e):
		result = super().event(e)
		if e.type() == QEvent.LayoutRequest:
			self._fit_buttons()
		return result

class Splitter(QSplitter):
	def createHandle(self):
		result = QSplitterHandle(self.orientation(), self)
		result.installEventFilter(self)
		return result
	def eventFilter(self, splitter_handle, event):
		if event.type() == QEvent.MouseButtonDblClick:
			self._distribute_handles_evenly(splitter_handle.width())
			return True
		return False
	def _distribute_handles_evenly(self, handle_width):
		width_increment = self.width() // self.count()
		for i in range(1, self.count()):
			self.moveSplitter(i * width_increment - handle_width // 2, i)
