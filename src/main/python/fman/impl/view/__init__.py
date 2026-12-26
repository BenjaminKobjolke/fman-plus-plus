from collections.abc import Callable
from typing import Optional

from fbs_runtime.platform import is_mac
from fman.impl.frameless_dialog import extra_margin
from fman.impl.model.table import DimmedRole
from fman.impl.model.shading import ShadeRole, SHADE_BOLD
from fman.impl.util.qt import WA_MacShowFocusRect, Key_Home, Key_End, \
	ShiftModifier, Key_Return, Key_Enter, ToolTipRole, connect_once
from fman.impl.view.pane_surface import PaneSurface
from fman.impl.view.context_menu_actions import FileMenuSource
from fman.impl.view.context_menu_builder import populate_context_menu
from fman.impl.view.drag_and_drop import DragAndDrop
from fman.impl.view.move_without_updating_selection import \
	MoveWithoutUpdatingSelection
from fman.impl.view.resize_cols_to_contents import ResizeColumnsToContents
from fman.impl.view.scrollbar_below_header import install_scrollbar_below_header
from fman.impl.view.scroll_margin import ScrollMargin
from fman.impl.view.single_row_mode import SingleRowMode
from fman.impl.view.right_button_selection import RightButtonSelection
from fman.impl.view.drag_range_selection import DragRangeSelection
from fman.impl.view.header_sort_arrow import HeaderSortArrow, SortArrowPosition, \
	place_sort_arrow, as_header_option
from PyQt5 import sip
from PyQt5.QtCore import QEvent, QItemSelection, QItemSelectionModel as QISM, \
	QRect, Qt, pyqtSignal, QRectF
from PyQt5.QtGui import QPen, QContextMenuEvent, QPainter, \
	QPainterPath, QRegion
from PyQt5.QtWidgets import QAbstractItemView, QTableView, QLineEdit, \
	QVBoxLayout, QStyle, QStyledItemDelegate, QProxyStyle, QHeaderView, \
	QToolTip, QMenu, QStyleOption, QStyleOptionHeader, QWidget

class FileListView(
	PaneSurface, SingleRowMode, MoveWithoutUpdatingSelection,
	RightButtonSelection, DragRangeSelection, DragAndDrop,
	ResizeColumnsToContents, ScrollMargin
):
	activated = pyqtSignal()

	def __init__(self, parent, get_context_menu, *,
			get_command_view: Callable[[], QAbstractItemView] | None = None):
		super().__init__(parent)
		self._get_context_menu = get_context_menu
		self.get_command_view = get_command_view or (lambda: self)
		self.key_press_event_filter = lambda event: False
		self.wheel_event_filter = lambda event: False
		self.setShowGrid(False)
		# Invisible unless the theme sets pane_alt_row_bg: unset, the stripe is clear
		self.setAlternatingRowColors(True)
		self.setSortingEnabled(True)
		self.setAttribute(WA_MacShowFocusRect, 0)
		self.horizontalHeader().setStretchLastSection(True)
		self.horizontalHeader().setHighlightSections(False)
		self.horizontalHeader().setDefaultAlignment(Qt.AlignLeft)
		self.setWordWrap(False)
		self.setTabKeyNavigation(False)
		# Double click should not open editor:
		self.setEditTriggers(self.NoEditTriggers)
		self._init_vertical_header()
		self._delegate = FileListItemDelegate()
		self.add_delegate(self._delegate)
		self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
		install_scrollbar_below_header(self)
		self.setContextMenuPolicy(Qt.DefaultContextMenu)
		self._urls_being_loaded = []
		# Commands' is_visible() read the selection once per palette entry;
		# rebuilding 10,000 URLs each time stalled the GUI thread.
		self._selected_files = None
		self._loading_text = ''
		# Every background the theme places, plus this pane's position in
		# the window. Both are needed at paint time rather than only the
		# resolved list, because "pane.active" changes hands as the user
		# moves between panes - see fman.impl.background.for_pane.
		self._backgrounds = ()
		self._pane_index = 0
	def _header(self):
		return self.horizontalHeader()
	def contextMenuEvent(self, event):
		if self.swallows_mouse_context_menu(event):
			return
		index = self.indexAt(event.pos())
		y_offset = 0 if event.reason() == QContextMenuEvent.Mouse \
			else self.horizontalHeader().height()
		self.show_context_menu(event, index, y_offset)
	def _show_context_menu_for(self, event, index):
		self.show_context_menu(event, index, 0)
	def show_context_menu(self, event, index, y_offset):
		updated_selection = False
		if index.isValid():
			file_under_mouse = self.model().url(index)
			if event.reason() == QContextMenuEvent.Mouse:
				# Our context menu implementation simply calls plugin commands.
				# Many commands act on the selected files, or the file under the
				# cursor if no file is selected. This lets the user press Insert
				# to select files and move the cursor down, then perform actions
				# on the selected files above - and not(!) the file under the
				# cursor.
				# Consider what happens in the above scenario when the user
				# launches the context menu on the file under the cursor with
				# the mouse. The expectation would be for this to act on the
				# file under the cursor (because it was just selected with the
				# mouse). But without special treatment of this case, our
				# implementation would call the command on the selected files,
				# as if it had been invoked via the keyboard.
				# To solve this, we reset the selection to the file that was
				# clicked on when the user opens the context menu by mouse. This
				# way, the command sees (and naturally acts on) the correct
				# "selected" file. This behaviour exactly mimics that of Total
				# Commander.
				model = self.selectionModel()
				if not model.isSelected(index):
					model.select(index, QISM.ClearAndSelect | QISM.Rows)
					updated_selection = True
		else:
			file_under_mouse = None
		try:
			menu = Menu(self)
			source = FileMenuSource.capture(self)
			entries = self._get_context_menu(
				event, file_under_mouse, self, y_offset
			)
			if callable(entries):
				# Shows the Windows menu. Returns entries only if that failed.
				entries = entries()
			if not entries:
				return
			populate_context_menu(menu, entries)
			pos = event.globalPos()
			pos.setY(pos.y() + y_offset)
			menu.file_source = source
			try:
				menu.exec(pos)
			finally:
				menu.file_source = None
		finally:
			if updated_selection and not sip.isdeleted(self):
				self.clearSelection()
	def toggle_selection(self, file_url):
		self._change_selection(file_url, QISM.Toggle)
	def select(self, file_urls, ignore_errors=False):
		if isinstance(file_urls, str):
			raise ValueError('It should be select([file]) not select(file).')
		self._change_rows(file_urls, QISM.Select, ignore_errors)
	def _change_rows(self, file_urls, action, ignore_errors):
		# One selectionChanged for all rows: a copy can deselect thousands.
		model, selection = self.model(), QItemSelection()
		last_col = model.columnCount() - 1
		first = last = None
		try:
			for url in file_urls:
				try:
					row = model.find(url).row()
				except ValueError:
					if ignore_errors:
						continue
					raise
				if first is None:
					first = last = row
				elif row == last + 1:
					last = row
				else:
					selection.select(model.index(first, 0), model.index(last, last_col))
					first = last = row
		finally:
			if first is not None:
				selection.select(model.index(first, 0), model.index(last, last_col))
			if selection:
				self.selectionModel().select(selection, action | QISM.Rows)
	def deselect(self, file_urls, ignore_errors=False):
		if isinstance(file_urls, str):
			raise ValueError(
				'It should be deselect([file]) not deselect(file).'
			)
		self._change_rows(file_urls, QISM.Deselect, ignore_errors)
	def _change_selection(self, file_url, action, ignore_errors=False):
		try:
			row = self.model().find(file_url)
		except ValueError:
			if not ignore_errors:
				raise
		else:
			self.selectionModel().select(row, action | QISM.Rows)
	def get_selected_files(self):
		if self._selected_files is None:
			indexes = self.selectionModel().selectedRows(column=0)
			self._selected_files = [self.model().url(index) for index in indexes]
		return list(self._selected_files)
	def _forget_selected_files(self, *_):
		self._selected_files = None
	def get_file_under_cursor(self):
		index = self.currentIndex()
		if index.isValid():
			return self.model().url(index)
	def place_cursor_at(self, file_url):
		self.setCurrentIndex(self.model().find(file_url))
	def edit_name(self, file_url, selection_start=0, selection_end=None):
		def on_editor_shown(editor):
			set_selection(editor, selection_start, selection_end)
		connect_once(self._delegate.editor_shown, on_editor_shown)
		self.edit(self.model().find(file_url))
	def keyPressEvent(self, event):
		if event.key() in (Key_Return, Key_Enter) \
			and self.state() == self.EditingState:
			# When we're editing - ie. renaming a file - and the user presses
			# Enter, we don't want that key stroke to propagate because it's
			# already "handled" by the editor closing. So "ignore" the event:
			return
		if not self.key_press_event_filter(event):
			super().keyPressEvent(event)
	def wheelEvent(self, event):
		if self.wheel_event_filter(event):
			event.accept()
		else:
			super().wheelEvent(event)
	def setModel(self, model):
		old_model = self.model()
		if old_model:
			self._disconnect_signals(old_model)
		super().setModel(model)
		self._forget_selected_files()
		self._connect_signals(model)
		self.selectionModel().selectionChanged.connect(self._forget_selected_files)
	def _connect_signals(self, model):
		model.sort_order_changed.connect(self._on_sort_order_changed)
		model.transaction_ended.connect(self._on_transaction_ended)
		for signal in self._row_signals(model):
			signal.connect(self._forget_selected_files)
	def _disconnect_signals(self, model):
		model.sort_order_changed.disconnect(self._on_sort_order_changed)
		model.transaction_ended.disconnect(self._on_transaction_ended)
		for signal in self._row_signals(model):
			signal.disconnect(self._forget_selected_files)
	def _row_signals(self, model):
		# Qt drops removed rows from the selection without selectionChanged;
		# layoutChanged reorders the selected rows.
		return (
			model.modelReset, model.layoutChanged, model.rowsInserted,
			model.rowsRemoved
		)
	def _on_sort_order_changed(self, column, order):
		self.sortByColumn(column, order)
	def _on_transaction_ended(self):
		if self.model().rowCount() > 0:
			current = self.currentIndex()
			if not current.isValid():
				# This can for instance occur when the file list was previously
				# empty and a filter was removed so now there are files. Ensure
				# we have a valid cursor in this case:
				self.move_cursor_home()
			else:
				# Need to execute the layout or else _is_row_visible(...)
				# sometimes gives the wrong result. Also, without re-layouting,
				# scrollTo(...) has no effect when there are now more rows than
				# before so that `current` has been scrolled out of view.
				self.executeDelayedItemsLayout()
				if not self._is_row_visible(current.row()):
					self.scrollTo(current, self.PositionAtTop)
	def _is_row_visible(self, i):
		visible = self.get_visible_row_range()
		return visible.start <= i < visible.stop
	def paintEvent(self, event):
		self.request_rows(self._get_rows_visible_but_not_loaded())
		# Before super(), so the rows are drawn on top of the image. The
		# QSS rule that lets it show through is keyed on the property
		# set_backgrounds sets - see impl/view/backgrounds.py.
		self._paint_backgrounds()
		super().paintEvent(event)
		if self._loading_text and not self.model().rowCount():
			self._paint_loading_text()
	def focusInEvent(self, event):
		super().focusInEvent(event)
		self.activated.emit()
		self._repaint_if_focus_matters()
	def focusOutEvent(self, event):
		super().focusOutEvent(event)
		self._repaint_if_focus_matters()
	def request_rows(self, rows):
		rows = [row for row in rows if not self.model().row_is_loaded(row)]
		urls = [
			self.model().url(self.model().index(row, 0))
			for row in rows
		]
		for url in self._urls_being_loaded:
			try:
				i = urls.index(url)
			except ValueError:
				continue
			del rows[i]
			del urls[i]
		if not rows:
			return
		self._urls_being_loaded.extend(urls)
		def callback(location=self.model().get_location()):
			self._on_rows_loaded(location, urls)
		self.model().load_rows(rows, callback=callback)
	def _on_rows_loaded(self, location, urls):
		if location != self.model().get_location():
			return
		for url in urls:
			try:
				self._urls_being_loaded.remove(url)
			except ValueError:
				pass
	def _on_model_reset(self):
		self._urls_being_loaded = []
		super()._on_model_reset()
	def _init_vertical_header(self):
		# The vertical header is what would in Excel be displayed as the row
		# numbers 0, 1, ... to the left of the table. Qt displays it by default.
		vertical_header = self.verticalHeader()
		vertical_header.hide()
		# Don't let the vertical header determine the row height:
		vertical_header.setStyleSheet("QHeaderView::section { padding: 0px; }")
		vertical_header.setMinimumSectionSize(0)
		# Fixed, not ResizeToContents: that re-measured every row each time a
		# batch of rows finished loading. UniformRowHeights supplies the height.
		vertical_header.setSectionResizeMode(QHeaderView.Fixed)

class Menu(QMenu):
	file_source: FileMenuSource | None = None

	def resizeEvent(self, e):
		if is_mac():
			"""
			To mimic macOS's context menu, we need rounded corners.
			Ideally, we would want to simply use `border-radius` in QSS.
			Unfortunately, this does not work: Due to a bug in Qt [1], we get a
			completely filled rectangle with rounded corners drawn inside it.
			To work around this, we add a mask with rounded corners. This has
			the shortcoming that we don't get anti-aliasing because masks are
			only 0 or 1. Combining mask and border-radius to use a colored
			border does not work well either (the background color still shines
			through beyond the border). So we just use the mask.
			 [1]: https://bugreports.qt.io/browse/QTBUG-49965
			"""
			path = QPainterPath()
			path.addRoundedRect(QRectF(self.rect()), 4, 4)
			self.setMask(QRegion(path.toFillPolygon().toPolygon()))
		super().resizeEvent(e)

def set_selection(qlineedit, selection_start, selection_end=None):
	"""
	Set the selection and/or cursor on the given QLineEdit. The indices
	`selection_start` and `selection_end` identify the respective "gap" between
	characters, where the cursor can be placed. If you want to only set the
	cursor position without selecting anything, use
	selection_start = selection_end. The default of selection_end=None indicates
	that everything from selection_start until the end of the text is to be
	selected.
	"""
	text_len = len(qlineedit.text())
	if selection_end is None:
		selection_end = text_len
	cursor_pos = selection_start
	if selection_start == selection_end:
		qlineedit.setCursorPosition(cursor_pos)
	else:
		selection_len = selection_end - selection_start
		qlineedit.setSelection(cursor_pos, selection_len)

class FileListItemDelegate(QStyledItemDelegate):

	editor_shown = pyqtSignal(QLineEdit)

	def eventFilter(self, editor, event):
		if not editor:
			# Are required to return True iff "editor is a valid QWidget and the
			# given event is handled". No editor means not valid:
			return False
		if event.type() == QEvent.Show:
			self.editor_shown.emit(editor)
		elif event.type() == QEvent.KeyPress:
			# On Mac, the default implementation of Qt jumps to the first/last
			# list item when the user presses Home/End while editing a file. We
			# want to jump to the start/end of the text in the editor instead:
			key = event.key()
			if key in (Key_Home, Key_End):
				update_cursor = editor.home if key == Key_Home else editor.end
				update_cursor(bool(event.modifiers() & ShiftModifier))
				return True
		return False
	def adapt_style_option(self, option, index):
		if index.data(DimmedRole):
			# Hidden files: no State_Enabled grays the icon (QIcon.Disabled) and
			# gives QSS :disabled; flags stay enabled so selecting/renaming work.
			option.state &= ~QStyle.State_Enabled
		shade = index.data(ShadeRole)
		if shade and shade.style == SHADE_BOLD and shade.amount < 0.5 \
				and not option.state & QStyle.State_Selected:
			option.font.setBold(True)
		# We want to be able to style the first and last columns with QSS.
		# However, unlike QTreeView::item, QTableView::item has no :first or
		# :last selectors. We work around this by setting the fake
		# :has-children and :open selectors:
		if index.column() == 0:
			option.state |= QStyle.State_Children
		if index.column() == index.model().columnCount() - 1:
			option.state |= QStyle.State_Open
	def helpEvent(self, event, view, option, index):
		if not event or not view:
			# Mimic super implementation.
			return False
		if event.type() == QEvent.ToolTip:
			text_width = self.sizeHint(view.viewOptions(), index).width()
			column_width = view.columnWidth(index.column())
			if text_width > column_width:
				# Show the tooltip.
				tooltip_text = index.data(ToolTipRole)
			else:
				# Hide the tooltip.
				tooltip_text = ''
			QToolTip.showText(event.globalPos(), tooltip_text, view)
			return True
		return super().helpEvent(event, view, option, index)
	def createEditor(self, parent, option, index):
		result = super().createEditor(parent, option, index)
		result.setObjectName('editor')
		return result

class Layout(QVBoxLayout):
	def __init__(self, path_view, file_view, status_line):
		super().__init__()
		self.addWidget(path_view)
		self.addWidget(file_view)
		self.addWidget(status_line)
		self.setContentsMargins(0, 0, 0, 0)
		self.setSpacing(0)

class ProxyStyle(QProxyStyle):
	def __init__(
		self,
		base_style: Optional[QStyle] = None,
		sort_arrow_position: SortArrowPosition = SortArrowPosition.AFTER
	) -> None:
		super().__init__(base_style)
		self._header_sort_arrow = HeaderSortArrow(sort_arrow_position)

	def drawPrimitive(self, element, option, painter, widget):
		if element == QStyle.PE_IndicatorHeaderArrow:
			header_option = as_header_option(option)
			if header_option is not None:
				header_option = QStyleOptionHeader(header_option)
				header_option.rect = self._header_sort_arrow.arrow_rect(
					self, header_option, widget
				)
				super().drawPrimitive(element, header_option, painter, widget)
			else:
				super().drawPrimitive(element, option, painter, widget)
			return
		if element == QStyle.PE_FrameFocusRect:
			# Prevent the ugly dotted border around focused elements on Windows:
			return
		if element == QStyle.PE_IndicatorItemViewItemDrop:
			# This element draws the drop indicator during drag and drop
			# operations, ie. the rectangle around the drop target. In the case
			# of a tree view for instance, the drop target could be the tree
			# item that is under the mouse cursor while dragging.
			rect = option.rect
			pen_width = 2
			if not rect.height():
				# This happens in two cases:
				#  1) Qt allows dropping items "between" rows. The drop
				#     indicator in this case is a horizontal line between the
				#     two rows, indicated by a rect of height 0.
				#     (DropIndicatorPosition "AboveItem" and "BelowItem")
				#  2) When the mouse cursor isn't over any item
				#     (DropIndicatorPosition "OnViewport")
				# In both cases, we want to draw a rectangle around the entire
				# viewport:
				margin = pen_width // 2
				width = widget.width() - margin * 2
				height = widget.height() - margin * 2
				if isinstance(widget, QTableView):
					# Painting on a QTableView actually starts painting below
					# the header - at the ` in the below picture:
					#          ___________
					#         |___________|
					#         |`          |
					#         |           |
					#         |___________|
					#
					# The .height() however includes the header's height. This
					# means that the rectangle (w, h) starting at ` would extend
					# too far to the bottom. Correct for this:
					height -= widget.horizontalHeader().height()
				rect = QRect(margin, margin, width, height)
			painter.save()
			pen = QPen(option.palette.light().color())
			pen.setWidth(pen_width)
			painter.setPen(pen)
			painter.drawRect(rect)
			painter.restore()
			return
		super().drawPrimitive(element, option, painter, widget)
	def drawControl(
		self,
		element: QStyle.ControlElement,
		option: QStyleOption,
		painter: QPainter,
		widget: Optional[QWidget] = None
	) -> None:
		header_option = as_header_option(option)
		if element == QStyle.CE_Header and \
			header_option is not None and \
			header_option.sortIndicator != QStyleOptionHeader.None_ and \
			isinstance(widget, QHeaderView) and \
			widget.orientation() == Qt.Horizontal and \
			self._header_sort_arrow.position != SortArrowPosition.EDGE:
			section_option = QStyleOptionHeader(header_option)
			section_option.rect = self._header_sort_arrow.section_option(
				header_option, widget
			).rect
			label_rect = widget.style().subElementRect(
				QStyle.SE_HeaderLabel, section_option, widget
			)
			arrow_rect = widget.style().subElementRect(
				QStyle.SE_HeaderArrow, section_option, widget
			)
			gap = self.pixelMetric(QStyle.PM_HeaderMargin, option, widget)
			text_width = widget.fontMetrics().horizontalAdvance(header_option.text)
			placement = place_sort_arrow(
				self._header_sort_arrow.position,
				label_rect,
				text_width,
				arrow_rect,
				gap
			)
			super().drawControl(
				QStyle.CE_HeaderSection, section_option, painter, widget
			)
			label_option = QStyleOptionHeader(section_option)
			label_option.rect = placement.label
			super().drawControl(
				QStyle.CE_HeaderLabel, label_option, painter, widget
			)
			arrow_option = QStyleOptionHeader(section_option)
			arrow_option.rect = placement.arrow
			super().drawPrimitive(
				QStyle.PE_IndicatorHeaderArrow, arrow_option, painter, widget
			)
			return
		if element == QStyle.CE_HeaderLabel:
			header_option = as_header_option(option)
			if header_option is not None:
				header_option = QStyleOptionHeader(header_option)
				header_option.rect = self._header_sort_arrow.label_rect(
					self, header_option, widget
				)
				option = header_option
		super().drawControl(element, option, painter, widget)
	def pixelMetric(self, metric, option=None, widget=None):
		return super().pixelMetric(metric, option, widget) + \
			extra_margin(metric, widget)
	def styleHint(self, hint, *args):
		if hint == self.SH_ProgressDialog_TextLabelAlignment:
			return Qt.AlignLeft | Qt.AlignVCenter
		return super().styleHint(hint, *args)
