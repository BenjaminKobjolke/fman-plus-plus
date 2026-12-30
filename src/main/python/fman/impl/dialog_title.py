"""The title line of dialogs that are shown without an OS title bar."""

from fman import APP_NAME
from fman.impl.workers_label import FixedWidthLabel
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QVBoxLayout, QWidget

class DialogTitle(FixedWidthLabel):
	def __init__(self, text: str = '', parent: QWidget | None = None) -> None:
		super().__init__(text or APP_NAME, parent)
		self.setObjectName('dialog-title')
		self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

def with_title(widget: QWidget, title: str) -> QWidget:
	"""Wrap `widget` for layouts that cannot insert a row above it."""
	result = QWidget(widget.parentWidget())
	layout = QVBoxLayout(result)
	layout.setContentsMargins(0, 0, 0, 0)
	layout.addWidget(DialogTitle(title, result))
	layout.addWidget(widget)
	return result
