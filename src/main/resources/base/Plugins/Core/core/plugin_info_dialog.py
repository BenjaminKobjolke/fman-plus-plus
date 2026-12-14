"""Show a plugin description before installing it."""
from math import ceil

from PyQt5.QtGui import QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import (
	QApplication, QDialog, QDialogButtonBox, QTextBrowser,
	QVBoxLayout,
)

from fman.impl.quicksearch_text_sizes import TEXT_STEP_PTS
from fman.impl.util.qt.thread import run_in_main_thread

BACK_LABEL = 'Back'
INSTALL_LABEL = 'Install'
MAX_WINDOW_SHARE = .8


@run_in_main_thread
def show_plugin_info(title, markdown, font_pts):
	dialog = _PluginInfoDialog(
		title, markdown, font_pts, QApplication.activeWindow()
	)
	return dialog.exec_() == QDialog.Accepted


class _PluginInfoDialog(QDialog):
	def __init__(self, title, markdown, font_pts, parent):
		super().__init__(parent)
		self.setWindowTitle(title)
		layout = QVBoxLayout(self)
		self._description = QTextBrowser(self)
		font = self._description.font()
		font.setPointSizeF(font_pts)
		self._description.setFont(font)
		self._description.document().setDefaultFont(font)
		self._description.setMarkdown(markdown)
		self._set_heading_sizes(font_pts)
		self._description.setOpenExternalLinks(True)
		layout.addWidget(self._description)

		buttons = QDialogButtonBox(self)
		self._buttons = buttons
		buttons.addButton(BACK_LABEL, QDialogButtonBox.RejectRole)
		install = buttons.addButton(INSTALL_LABEL, QDialogButtonBox.AcceptRole)
		install.setDefault(True)
		install.setFocus()
		buttons.accepted.connect(self.accept)
		buttons.rejected.connect(self.reject)
		layout.addWidget(buttons)

		self._fit_size()

	def _set_heading_sizes(self, font_pts):
		document = self._description.document()
		block = document.begin()
		while block.isValid():
			if block.blockFormat().headingLevel() > 0:
				cursor = QTextCursor(block)
				char_format = QTextCharFormat()
				char_format.setFontPointSize(font_pts + TEXT_STEP_PTS)
				cursor.setBlockCharFormat(char_format)
			block = block.next()

	def _fit_size(self):
		self._description.ensurePolished()
		parent = self.parentWidget() or QApplication.activeWindow()
		if parent is None:
			available_geometry = QApplication.primaryScreen().availableGeometry()
			parent_size = available_geometry.size()
		else:
			parent_size = parent.size()
		cap_width = int(parent_size.width() * MAX_WINDOW_SHARE)
		cap_height = int(parent_size.height() * MAX_WINDOW_SHARE)

		layout = self.layout()
		margins = layout.contentsMargins()
		frame = self._description.frameWidth() * 2
		document_margin = self._description.document().documentMargin() * 2
		scrollbar = self._description.verticalScrollBar().sizeHint().width()
		width_extras = frame + document_margin + margins.left() + \
			margins.right() + scrollbar
		available_width = max(1, cap_width - width_extras)
		# Measure a detached copy: the browser lays its own document out to its
		# (still tiny) viewport width and would override setTextWidth.
		document = self._description.document().clone(self)
		document.setTextWidth(available_width)
		text_width = min(
			available_width,
			ceil(document.idealWidth())
		)
		document.setTextWidth(text_width)
		text_height = ceil(document.size().height())
		height_extras = frame + document_margin + margins.top() + \
			margins.bottom() + layout.spacing() + self._buttons.sizeHint().height()
		width = min(cap_width, ceil(text_width + width_extras))
		height = min(cap_height, ceil(text_height + height_extras))
		self.resize(width, height)
