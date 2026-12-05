"""Browse a folder hierarchy as horizontally arranged file lists."""

from PyQt5.QtCore import QEvent, Qt, pyqtSignal
from PyQt5.QtWidgets import QHBoxLayout, QScrollArea, QWidget
from fman.impl.view.miller_preview import MillerPreview


class MillerColumnsView(QScrollArea):
	"""Show a file list for each folder in the selected folder hierarchy."""

	active_view_changed = pyqtSignal(object)
	activated = pyqtSignal()

	def __init__(self, file_view, create_column, is_directory, parent=None):
		super().__init__(parent or file_view.parentWidget())
		self._file_view = file_view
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
		self.setWidgetResizable(True)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
		self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
		self.setWidget(self._content)
		self._layout.addWidget(file_view)
		self._connect_column(file_view, 0)
		file_view.show()

	def active_view(self):
		return self._columns[self._active_index]

	def columns(self):
		return tuple(self._columns)

	def child_columns(self):
		return tuple(self._columns[1:])

	def set_icon_size(self, size):
		for view in self._columns:
			view.setIconSize(size)

	def set_style_sheet(self, css):
		for view in self._columns:
			view.setStyleSheet(css)

	def set_backgrounds(self, backgrounds, pane_index):
		for view in self._columns:
			view.set_backgrounds(backgrounds, pane_index)

	def set_loading(self, text):
		for view in self._columns:
			view.set_loading(text)

	def reset(self):
		self._remove_columns_after(0)

	def detach_root_view(self):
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
		view.activated.connect(lambda view=view: self._activate(view))
		view.selectionModel().currentChanged.connect(
			lambda current, _previous, view=view: self._current_changed(view, current)
		)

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
		return super().eventFilter(watched, event)

	def _activate(self, view):
		self._active_index = self._columns.index(view)
		self.active_view_changed.emit(view)
		self.activated.emit()

	def _current_changed(self, view, index):
		self._activate(view)
		column_index = self._columns.index(view)
		self._remove_columns_after(column_index)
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
		self._active_index = index


