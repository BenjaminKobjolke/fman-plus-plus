"""Own the optional compact or thumbnail view and route pane-wide updates."""

from fman.impl.view.compact_view import CompactFileView
from fman.impl.view.thumbnail_settings import ThumbnailSettings
from fman.impl.view.thumbnail_view import ThumbnailFileView
from fman.impl.view.miller_columns_view import MillerColumnsView
from PyQt5.QtCore import QSize
from PyQt5.QtWidgets import QWidget


class PaneViewMode:
	"""Switch a pane between details, compact, and thumbnail file views."""

	DETAILS = 'details'
	COMPACT = 'compact'
	THUMBNAILS = 'thumbnails'
	MILLER_COLUMNS = 'miller_columns'

	def __init__(self, pane_widget, file_view, on_activated=None,
			 on_doubleclicked=None):
		self._pane_widget = pane_widget
		self._file_view = file_view
		self._alt_view = None
		self._mode = self.DETAILS
		self._thumbnail_settings = ThumbnailSettings()
		self._miller_preview_settings = None
		self._miller_tab_switches_pane = True
		self._style_sheet = ''
		self._on_activated = on_activated
		self._on_doubleclicked = on_doubleclicked

	def is_compact(self):
		return self._mode == self.COMPACT

	def is_thumbnails(self):
		return self._mode == self.THUMBNAILS

	def is_miller_columns(self):
		return self._mode == self.MILLER_COLUMNS

	def visible_view(self):
		if self._mode != self.DETAILS and self._alt_view is not None:
			return self._alt_view
		return self._file_view

	def active_file_view(self):
		view = self.visible_view()
		return view.active_view() if self.is_miller_columns() else view

	def table_view(self):
		"""Return the details table that holds the sort and column state."""
		if self.is_miller_columns():
			return self._alt_view.active_view()
		return self._file_view

	def miller_child_columns(self):
		if self.is_miller_columns():
			return self._alt_view.child_columns()
		return ()

	def miller_columns(self):
		"""The columns' folders and the active column's index, or None."""
		if self.is_miller_columns() and self._alt_view is not None:
			return (
				self._alt_view.column_locations(), self._alt_view.active_index()
			)
		return None

	def set_compact(self, compact):
		if compact:
			self.set_mode(self.COMPACT)
		elif self.is_compact():
			self.set_mode(self.DETAILS)

	def set_thumbnails(self, thumbnails):
		if thumbnails:
			self.set_mode(self.THUMBNAILS)
		elif self.is_thumbnails():
			self.set_mode(self.DETAILS)

	def set_miller_columns(self, enabled):
		if enabled:
			self.set_mode(self.MILLER_COLUMNS)
		elif self.is_miller_columns():
			self.set_mode(self.DETAILS)

	def set_thumbnail_settings(self, settings):
		self._thumbnail_settings = settings
		if self.is_thumbnails() and self._alt_view is not None:
			self._alt_view.set_thumbnail_settings(settings)

	def set_miller_tab_switches_pane(self, enabled):
		self._miller_tab_switches_pane = enabled
		if self.is_miller_columns() and self._alt_view is not None:
			self._alt_view.set_tab_switches_pane(enabled)

	def set_miller_preview(self, enabled, settings=None):
		self._miller_preview_settings = settings if enabled else None
		if self.is_miller_columns() and self._alt_view is not None:
			self._alt_view.set_preview_enabled(enabled, settings)

	def set_mode(self, mode):
		if mode not in (self.DETAILS, self.COMPACT, self.THUMBNAILS,
					self.MILLER_COLUMNS):
			raise ValueError('Unsupported pane view mode: %s' % mode)
		if mode == self._mode:
			return

		had_focus = self._pane_has_focus()
		old_view = self._alt_view
		self._alt_view = None if mode == self.DETAILS else self._create_view(mode)
		self._mode = mode
		self._show_active_view()
		self._dispose_view(old_view)
		# Moving the focused root view in or out of the Miller scroll area
		# clears focus, which left the pane deaf to the keyboard.
		if had_focus:
			self.active_file_view().setFocus()

	def _pane_has_focus(self):
		focus = QWidget.window(self._pane_widget).focusWidget()
		return focus is not None and self._pane_widget.isAncestorOf(focus)

	def _create_view(self, mode):
		layout = self._pane_widget.layout()
		insert_at = max(0, layout.indexOf(self._file_view))
		if mode == self.MILLER_COLUMNS:
			view = MillerColumnsView(
				self._file_view, self._pane_widget.create_miller_column,
				self._pane_widget._model._fs.is_dir, self._pane_widget,
				getattr(
					self._pane_widget, 'other_pane_visible', lambda: True
				)
			)
			view.active_view_changed.connect(
				self._pane_widget._on_miller_active_view_changed
			)
			view.set_tab_switches_pane(self._miller_tab_switches_pane)
			if self._miller_preview_settings is not None:
				view.set_preview_enabled(True, self._miller_preview_settings)
		elif mode == self.COMPACT:
			view = CompactFileView(self._file_view, self._on_doubleclicked)
		else:
			view = ThumbnailFileView(self._file_view,
									 on_doubleclicked=self._on_doubleclicked)
		if self._on_activated is not None:
			view.activated.connect(self._on_activated)
		if mode != self.MILLER_COLUMNS:
			view.setModel(self._file_view.model())
			view.setSelectionModel(self._file_view.selectionModel())
		if mode == self.COMPACT:
			view.setIconSize(self._file_view.iconSize())
		elif mode == self.THUMBNAILS:
			view.set_thumbnail_settings(self._thumbnail_settings)
		if mode == self.MILLER_COLUMNS:
			view.set_style_sheet(self._style_sheet or self._file_view.styleSheet())
		else:
			view.setStyleSheet(self._style_sheet or self._file_view.styleSheet())
		view.set_backgrounds(
			getattr(self._file_view, '_backgrounds', ()),
			getattr(self._file_view, '_pane_index', 0),
			getattr(self._file_view, '_glass_alpha', None)
		)
		view.set_loading(getattr(self._file_view, '_loading_text', ''))
		layout.insertWidget(insert_at, view)
		view.hide()
		return view

	def _dispose_view(self, view):
		if view is None:
			return
		layout = self._pane_widget.layout()
		index = layout.indexOf(view)
		if isinstance(view, MillerColumnsView):
			view.dispose()
			view.detach_root_view()
			layout.insertWidget(index, self._file_view)
		layout.removeWidget(view)
		view.hide()
		view.deleteLater()

	def _show_active_view(self):
		view = self.visible_view()
		mounted = getattr(self._pane_widget, '_mounted_widget', None)
		if mounted is None:
			self._file_view.setVisible(
				view is self._file_view or self.is_miller_columns()
			)
			if self._alt_view is not None:
				self._alt_view.setVisible(view is self._alt_view)
			self._set_focus_proxy(self.active_file_view())

	def _set_focus_proxy(self, view):
		self._pane_widget.setFocusProxy(view)
		location_bar = getattr(self._pane_widget, '_location_bar', None)
		if location_bar is not None:
			location_bar.setFocusProxy(view)

	def hide(self):
		"""Hide the current file view while a viewer is mounted."""
		self.visible_view().setVisible(False)

	def restore(self):
		"""Restore whichever file view is active after a viewer is unmounted."""
		self._show_active_view()

	def set_icon_size(self, size):
		icon_size = QSize() if size is None else QSize(size, size)
		self._file_view.setIconSize(icon_size)
		if self.is_miller_columns() and self._alt_view is not None:
			self._alt_view.set_icon_size(icon_size)
		if self.is_compact() and self._alt_view is not None:
			self._alt_view.setIconSize(icon_size)
			self._alt_view.set_grid_width()

	def set_style_sheet(self, css):
		self._style_sheet = css
		self._file_view.setStyleSheet(css)
		if self._alt_view is not None:
			if self.is_miller_columns():
				self._alt_view.set_style_sheet(css)
			else:
				self._alt_view.setStyleSheet(css)

	def set_backgrounds(self, backgrounds, pane_index, glass_alpha=None):
		self._file_view.set_backgrounds(backgrounds, pane_index, glass_alpha)
		if self._alt_view is not None:
			self._alt_view.set_backgrounds(backgrounds, pane_index, glass_alpha)

	def set_loading(self, text):
		self._file_view.set_loading(text)
		if self._alt_view is not None:
			self._alt_view.set_loading(text)
