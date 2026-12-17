"""A Quicksearch in a window of its own, so it can stay open next to the panes."""

from threading import Event

from fman.impl.quicksearch import Quicksearch
from fman.impl.tool_windows import minimize_button
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtWidgets import QSizePolicy


class QuicksearchWindow(Quicksearch):
	"""
	A tool window, like the progress dialogs: Tab moves between it and the
	panes, and its button minimizes it to the status bar. `closed` is set once
	the user accepted or canceled it, when get_result() is final.
	"""

	def __init__(
		self, main_window, app, css, get_items, title, query='', item=0,
		alt_accept=False, width_store=None
	):
		self._tool_windows = main_window.get_tool_windows()
		self._minimize_button = None
		self.closed = Event()
		super().__init__(
			main_window, app, css, get_items, query=query, item=item,
			alt_accept=alt_accept, width_store=width_store
		)
		self.setWindowFlags(
			Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
		self.setWindowTitle(title)
		self._minimize_button = minimize_button(self, self.minimize)
		self._show_title(title)
		self._tool_windows.register(self, True)
		self.finished.connect(self._on_finished)

	def _show_title(self, title):
		# After the base class chose the width: a long folder path in the title
		# is cut off instead of widening the window.
		self._header.setText(title)
		self._header.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
		self._header.setContentsMargins(
			0, 0, self._header.sizeHint().height(), 0)
		self._header.show()
		self._adjust_item_list_ize()
		self._place_minimize_button()

	def _place_minimize_button(self):
		margin = 3
		row = self._header.sizeHint().height()
		side = row - 2 * margin
		self._minimize_button.setGeometry(
			self.width() - side - margin, margin, side, side)

	@classmethod
	def bring_back(cls, main_window, title):
		for window in main_window.findChildren(cls):
			if window.windowTitle() == title and not window.closed.is_set():
				window.bring_to_front()
				return True
		return False

	def open_over(self, main_window):
		# The upper part, because the window grows downwards with its hits.
		self.move(main_window.mapToGlobal(QPoint(
			(main_window.width() - self.width()) // 2,
			main_window.height() // 4
		)))
		self.show()
		self.bring_to_front()

	def bring_to_front(self):
		self._tool_windows.restore(self)
		self.raise_()
		self.activateWindow()

	def minimize(self):
		self._tool_windows.minimize(self, self.windowTitle())

	def focusNextPrevChild(self, next):
		# Tab leaves for the panes, as in ProgressDialog. Shift+Tab still moves
		# between the input and the minimize button.
		if next:
			self.parent().focus_after_tool_window(self)
			return True
		return super().focusNextPrevChild(next)

	def showEvent(self, event):
		super().showEvent(event)
		self._tool_windows.shown(self)
		self._query.setFocus()
		# Refreshes requested while the window was minimized were dropped.
		self._refresh()

	def resizeEvent(self, event):
		super().resizeEvent(event)
		if self._minimize_button is not None:
			self._place_minimize_button()

	def _on_finished(self):
		self._tool_windows.remove(self)
		self.deleteLater()
		self.closed.set()
