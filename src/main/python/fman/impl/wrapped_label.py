"""A dialog label whose preferred width adapts to the available height."""

from PyQt5.QtCore import QSize
from PyQt5.QtWidgets import QLabel, QWidget

from fman.impl.frameless_dialog import text_height_limit, text_width_cap, \
	text_wrap_width


class WrappedLabel(QLabel):
	"""Keep short messages compact and give long messages room to wrap."""

	def __init__(self, text: str = '', parent: QWidget | None = None) -> None:
		super().__init__(text, parent)
		self.setWordWrap(True)

	def sizeHint(self) -> QSize:
		width = min(
			self._natural_width(), text_wrap_width(self, text_height_limit(self))
		)
		return QSize(width, self.heightForWidth(width))

	def minimumSizeHint(self) -> QSize:
		hint = super().minimumSizeHint()
		hint.setWidth(min(hint.width(), text_width_cap(self)))
		return hint

	def _natural_width(self) -> int:
		# Changing word wrap here would invalidate the layout during measurement.
		self.ensurePolished()
		unwrapped = QLabel(
			self.text(), font=self.font(), textFormat=self.textFormat(),
			margin=self.margin(), alignment=self.alignment()
		)
		unwrapped.setContentsMargins(self.contentsMargins())
		indent = self.indent()
		if indent < 0 and self.frameWidth():
			indent = self.fontMetrics().horizontalAdvance('x') - 2 * self.margin()
		unwrapped.setIndent(indent)
		return unwrapped.sizeHint().width()
