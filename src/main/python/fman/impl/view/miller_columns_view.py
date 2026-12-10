"""Browse a folder hierarchy as horizontally arranged file lists."""

from PyQt5.QtCore import QEvent, Qt, pyqtSignal
from PyQt5.QtWidgets import QHBoxLayout, QScrollArea, QWidget
from fman.impl.util.qt import connect_once
from fman.impl.util.qt.thread import run_in_main_thread
from fman.impl.view.miller_preview import MillerPreview


class MillerColumnsView(QScrollArea):
	"""Show a file list for each folder in the selected folder hierarchy."""

	active_view_changed = pyqtSignal(object)
	activated = pyqtSignal()

	def __init__(
		self, file_view, create_column, is_directory, parent=None,
		other_pane_visible=lambda: True
	):
		super().__init__(parent or file_view.parentWidget())
		self._file_view = file_view
		self._other_pane_visible = other_pane_visible
		self._create_column = create_column
		self._is_directory = is_directory
		self._content = QWidget(self)
		self._layout = QHBoxLayout(self._content)
		self._layout.setContentsMargins(0, 0, 0, 0)
		self._layout.setSpacing(0)
		self._columns = [file_view]
		self._active_index = 0
		self._preview_enabled = False
		self._preview_settings = None
		self._preview_view = None
		self._tab_switches_pane = True
		self.setWidgetResizable(True)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
		self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
		self.setWidget(self._content)
		self._layout.addWidget(file_view)
		self._root_connections = self._connect_column(file_view, 0)
		file_view.show()
		self._open(file_view)

	def active_view(self):
		return self._columns[self._active_index]

	def columns(self):
		return tuple(self._columns)

	def child_columns(self):
		return tuple(self._columns[1:])

	def column_locations(self):
		return [view.model().get_location() for view in self._columns]

	def active_index(self):
		return self._active_index

	# Both run from a model's location_loaded, which a worker thread emits.
	@run_in_main_thread
	def restore_columns(self, urls, active_index):
		"""Reopen the folders of column_locations() once the root has loaded."""
		if not urls or self._columns[0].model().get_location() != urls[0]:
			# The root fell back to another folder: the saved chain is stale.
			self._finish_restore(0)
			return
		self._remove_columns_after(0)
		self._restore_step(urls, active_index, 0)

	@run_in_main_thread
	def _restore_step(self, urls, active_index, index):
		if index + 1 >= len(urls):
			self._finish_restore(active_index)
			return
		view = self._columns[index]
		self._active_index = index
		try:
			# Moving the cursor lets _current_changed open the next column.
			view.place_cursor_at(urls[index + 1])
		except ValueError:
			self._finish_restore(active_index)
			return
		if len(self._columns) == index + 1:
			# The cursor already was on that row, so nothing opened it.
			self._open(view)
		if len(self._columns) == index + 1:
			self._finish_restore(active_index)
			return
		# The column's worker inserts its rows through the main thread before it
		# emits location_loaded, so it cannot emit before this connects.
		connect_once(
			self._columns[index + 1].model().location_loaded,
			lambda _url: self._restore_step(urls, active_index, index + 1)
		)

	def _finish_restore(self, active_index):
		self._active_index = min(active_index, len(self._columns) - 1)
		view = self._columns[self._active_index]
		self.active_view_changed.emit(view)
		focus = QWidget.window(self).focusWidget()
		if focus is not None and self.isAncestorOf(focus):
			view.setFocus()

	def set_icon_size(self, size):
		for view in self._columns:
			view.setIconSize(size)

	def set_style_sheet(self, css):
		for view in self._columns:
			view.setStyleSheet(css)

	def set_backgrounds(self, backgrounds, pane_index, glass_alpha=None):
		for view in self._columns:
			view.set_backgrounds(backgrounds, pane_index, glass_alpha)

	def set_loading(self, text):
		for view in self._columns:
			view.set_loading(text)

	@run_in_main_thread
	def reset(self):
		# Called through pane.set_path(...), which plugin commands run from
		# a worker thread; Qt widgets may only be deleted in the main thread.
		self._remove_columns_after(0)

	def detach_root_view(self):
		# The root view outlives this view: unhook it, or its cursor and
		# focus changes would keep driving a Miller view that was turned off.
		self._file_view.removeEventFilter(self)
		for signal, connection in self._root_connections:
			signal.disconnect(connection)
		self._layout.removeWidget(self._file_view)
		self._file_view.setParent(self.parentWidget())

	def dispose(self):
		for view in self._columns[1:]:
			model = view.model()
			if hasattr(model, 'shutdown'):
				model.shutdown()
				model.deleteLater()
		if self._preview_view is not None:
			self._preview_view._cache.clear()

	def focus_column(self, index):
		if index < 0 or index >= len(self._columns):
			return False
		view = self._columns[index]
		view.setFocus()
		self._activate(view)
		return True

	def focus_previous_column(self):
		return self.focus_column(self._active_index - 1)

	def focus_next_column(self):
		return self.focus_column(self._active_index + 1)

	def _connect_column(self, view, index):
		view.installEventFilter(self)
		return [
			(view.activated, view.activated.connect(
				lambda view=view: self._activate(view)
			)),
			(view.selectionModel().currentChanged,
				view.selectionModel().currentChanged.connect(
					lambda current, _previous, view=view:
						self._current_changed(view, current)
				)),
		]

	def eventFilter(self, watched, event):
		if event.type() != QEvent.KeyPress:
			return super().eventFilter(watched, event)
		if event.key() == Qt.Key_Right:
			current = self.active_view().currentIndex()
			if current.isValid() and self._is_directory(
				self.active_view().model().url(current)
			):
				if self.focus_next_column():
					event.accept()
					return True
		elif event.key() == Qt.Key_Left and self.focus_previous_column():
			event.accept()
			return True
		elif event.key() in (Qt.Key_Tab, Qt.Key_Backtab) and not \
				event.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
			# Qt reports Shift+Tab as Key_Backtab, but synthetic events may
			# send Key_Tab with Shift held.
			if event.key() == Qt.Key_Tab and \
					not event.modifiers() & Qt.ShiftModifier:
				moved = self.focus_next_column()
			else:
				moved = self.focus_previous_column()
			# At the first or last column, Tab switches pane - unless the user
			# chose to keep it inside the columns, or there is no pane to
			# switch to.
			leaves = self._tab_switches_pane and self._other_pane_visible()
			if moved or not leaves:
				event.accept()
				return True
		return super().eventFilter(watched, event)

	def set_tab_switches_pane(self, enabled):
		self._tab_switches_pane = enabled

	def _activate(self, view):
		self._active_index = self._columns.index(view)
		self.active_view_changed.emit(view)
		self.activated.emit()
		if view is self._columns[-1]:
			self._open(view)

	def _current_changed(self, view, index):
		# Only the active column opens folders. A column that has just loaded
		# places its own cursor on its first row; opening that would cascade
		# down the whole tree and steal the active column.
		if view is not self.active_view():
			return
		self._remove_columns_after(self._columns.index(view))
		self._open(view)

	def _open(self, view):
		index = view.currentIndex()
		if not index.isValid():
			return
		url = view.model().url(index)
		if self._is_directory(url):
			next_column = self._create_column(url, view)
			self._columns.append(next_column)
			self._layout.addWidget(next_column)
			self._connect_column(next_column, len(self._columns) - 1)
			next_column.show()
			self.ensureWidgetVisible(next_column)
		elif self._preview_enabled:
			self._show_preview(url)

	def set_preview_enabled(self, enabled, settings=None):
		self._preview_enabled = enabled
		self._preview_settings = settings if enabled else None
		if self._preview_view is not None:
			self._layout.removeWidget(self._preview_view)
			self._preview_view.deleteLater()
			self._preview_view = None
		if enabled:
			view = self.active_view()
			index = view.currentIndex()
			if index.isValid() and not self._is_directory(view.model().url(index)):
				self._show_preview(view.model().url(index))

	def _show_preview(self, url):
		if self._preview_settings is None or \
				self._preview_settings.wants_preview(url) is None:
			return
		if self._preview_view is None:
			self._preview_view = MillerPreview(
				self._preview_settings, self._content
			)
			self._layout.addWidget(self._preview_view)
		self._preview_view.set_file(url)
		self.ensureWidgetVisible(self._preview_view)

	def _remove_columns_after(self, index):
		if self._preview_view is not None:
			self._layout.removeWidget(self._preview_view)
			self._preview_view.deleteLater()
			self._preview_view = None
		for view in self._columns[index + 1:]:
			model = view.model()
			if hasattr(model, 'shutdown'):
				model.shutdown()
				model.deleteLater()
			self._layout.removeWidget(view)
			view.hide()
			view.deleteLater()
		self._columns = self._columns[:index + 1]
		if self._active_index > index:
			self._active_index = index
			self.active_view_changed.emit(self._columns[index])


