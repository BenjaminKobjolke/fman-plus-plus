from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QStyledItemDelegate, QStyle, QStyleOptionViewItem


def _get_preview(cache, index):
	model = index.model()
	if hasattr(model, 'url'):
		return cache.get(model.url(index))
	return None


class ThumbnailDelegate(QStyledItemDelegate):
	"""Draw a cached preview while retaining the file-view delegate behavior."""

	def __init__(self, view, cache, base_delegate):
		super().__init__(view)
		self._view = view
		self._cache = cache
		self._base_delegate = base_delegate

	def paint(self, painter, option, index):
		pixmap = _get_preview(self._cache, index)
		self._base_delegate.paint(painter, option, index)
		if pixmap is not None:
			style_option = QStyleOptionViewItem(option)
			self.initStyleOption(style_option, index)
			icon_rect = self._view.style().subElementRect(
				QStyle.SE_ItemViewItemDecoration, style_option, self._view
			)
			target = icon_rect.topLeft()
			target.setX(icon_rect.center().x() - pixmap.width() // 2)
			painter.drawPixmap(target, pixmap)

	def initStyleOption(self, option, index):
		self._base_delegate.initStyleOption(option, index)

	def helpEvent(self, event, view, option, index):
		return self._base_delegate.helpEvent(event, view, option, index)

	def createEditor(self, parent, option, index):
		return self._base_delegate.createEditor(parent, option, index)

	def eventFilter(self, editor, event):
		return self._base_delegate.eventFilter(editor, event)


class ThumbnailIconDelegate(QStyledItemDelegate):
	def __init__(self, view, cache):
		super().__init__(view)
		self._view = view
		self._cache = cache

	def adapt_style_option(self, option, index):
		option.features |= QStyleOptionViewItem.HasDecoration
		option.decorationSize = self._view.iconSize()
		if _get_preview(self._cache, index) is not None:
			option.icon = QIcon()
