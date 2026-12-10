"""
The text viewer's line-number gutter and its Go to line… command. Injected
into PaneTextView as a collaborator, the shape core/textviewer_cursor.py's
ViewerCursor uses, so core/textviewer.py stays under the 300-line file cap.

The gutter follows Qt's "Code Editor" example: the viewer's left viewport
margin makes room for it, updateRequest repaints it and blockCountChanged
resizes it, so tail mode and auto-reload (which call setPlainText) keep the
numbers right with no change to the reload code. Each number is drawn at the
top of its block, which is the first visual row of a wrapped line. Its colour
comes from the LineNumberGutter rule in styles.qss ($muted_fg); the Core
Theme.css cannot style it because fman/impl/theme.py only converts a fixed
list of selectors.
"""
from core.key_bindings import VIEWER_KEY_BINDINGS_FILE, key_hint
from core.settings import SETTINGS_FILE, get_setting, save_setting
from core.textviewer_cursor import go_to_line
from core.viewer_status import viewer_status
from fman import load_json, show_input
from PyQt5.QtCore import QEvent, QObject, QRect, QSize, Qt
from PyQt5.QtGui import QColor, QPainter, QPalette
from PyQt5.QtWidgets import QWidget
from typing import Optional

SETTING_KEY = 'text_viewer_line_numbers'
TOGGLE_COMMAND = 'text_toggle_line_numbers'
GO_TO_LINE_COMMAND = 'text_go_to_line'
# Palette hint while the user's Viewer Key Bindings.json still binds it.
GO_TO_LINE_DEFAULT_KEY = 'Ctrl+G'
_PADDING = 8

def gutter_digits(block_count: int) -> int:
	return len(str(max(1, block_count)))

def parse_line_number(text: str) -> Optional[int]:
	try:
		return int(text.strip())
	except ValueError:
		return None

class LineNumberGutter(QWidget):
	"""Paints the numbers of the viewer's visible blocks."""
	def __init__(self, view):
		super().__init__(view)
		self._view = view

	def sizeHint(self):
		digit = self._view.fontMetrics().horizontalAdvance('9')
		return QSize(
			gutter_digits(self._view.blockCount()) * digit + _PADDING, 0
		)

	def paintEvent(self, event):
		view = self._view
		painter = QPainter(self)
		painter.fillRect(event.rect(), QColor(view._bg))
		painter.setFont(view.font())
		painter.setPen(self.palette().color(QPalette.WindowText))
		row_height = view.fontMetrics().height()
		text_width = self.width() - _PADDING // 2
		block = view.firstVisibleBlock()
		top = view.blockBoundingGeometry(block) \
			.translated(view.contentOffset()).top()
		# Only the visible blocks: a 2 MB file stays as fast as a short one.
		while block.isValid() and top <= event.rect().bottom():
			bottom = top + view.blockBoundingRect(block).height()
			if block.isVisible() and bottom >= event.rect().top():
				painter.drawText(
					QRect(0, int(top), text_width, row_height),
					Qt.AlignRight, str(block.blockNumber() + 1)
				)
			block = block.next()
			top = bottom

class ViewerLineNumbers(QObject):
	"""Per-view gutter, its on/off switch and Go to line…"""
	def __init__(self, view):
		super().__init__(view)
		self._view = view
		self._gutter = LineNumberGutter(view)
		self._shown = bool(get_setting(SETTINGS_FILE, SETTING_KEY, True))
		self._gutter.setVisible(self._shown)
		view.blockCountChanged.connect(self._update_width)
		view.updateRequest.connect(self._on_update_request)
		view.installEventFilter(self)
		self._update_width()

	def eventFilter(self, watched, event):
		if event.type() == QEvent.Resize:
			rect = self._view.contentsRect()
			self._gutter.setGeometry(
				rect.left(), rect.top(), self._width(), rect.height()
			)
		elif event.type() == QEvent.FontChange:
			self._update_width()
		return False

	def _width(self):
		return self._gutter.sizeHint().width() if self._shown else 0

	def _update_width(self, *_):
		self._view.setViewportMargins(self._width(), 0, 0, 0)
		self._gutter.resize(self._width(), self._gutter.height())

	def _on_update_request(self, rect, dy):
		if dy:
			self._gutter.scroll(0, dy)
		else:
			self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
		if rect.contains(self._view.viewport().rect()):
			self._update_width()

	def toggle(self):
		self._shown = not self._shown
		self._gutter.setVisible(self._shown)
		self._update_width()
		save_setting(SETTINGS_FILE, SETTING_KEY, self._shown)
		viewer_status(
			self._view._nav.pane,
			'Line numbers on' if self._shown else 'Line numbers off'
		)

	def prompt_go_to_line(self):
		text = show_input('Go to line (1-%d):' % self._view.blockCount())
		if not text:
			return
		line = parse_line_number(text)
		if line is None:
			viewer_status(self._view._nav.pane, 'Not a line number: %s' % text)
			return
		# No selection: while editing, the next keystroke would replace it.
		go_to_line(self._view, line, select=False)
		self._view.setFocus()

	def actions(self):
		# ViewerAction tuples for the viewer palette (core/viewer_navigation.py).
		key_bindings = load_json(VIEWER_KEY_BINDINGS_FILE, default=[])
		toggle_title = 'Hide line numbers' if self._shown else 'Show line numbers'
		return [
			(toggle_title, self.toggle, '', TOGGLE_COMMAND),
			(
				'Go to line…', self.prompt_go_to_line,
				key_hint(key_bindings, GO_TO_LINE_COMMAND, GO_TO_LINE_DEFAULT_KEY),
				GO_TO_LINE_COMMAND
			),
		]

	def commands(self):
		# Merged into PaneTextView._bindable_commands() in both modes.
		return {
			TOGGLE_COMMAND: self.toggle,
			GO_TO_LINE_COMMAND: self.prompt_go_to_line,
		}
