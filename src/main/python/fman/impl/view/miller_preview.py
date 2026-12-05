"""Display one supported image preview beside a Miller column chain."""

from fman.impl.view.thumbnail_cache import ThumbnailCache
from fman.impl.view.thumbnail_settings import ThumbnailSettings
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QLabel


class MillerPreview(QLabel):
	"""Load supported previews through the shared thumbnail infrastructure."""

	def __init__(self, settings: ThumbnailSettings, parent=None):
		super().__init__(parent)
		self._cache = ThumbnailCache(settings, parent=self)
		self._cache.ready.connect(self._show_preview)
		self._url = None
		self.setAlignment(Qt.AlignCenter)
		self.setMinimumWidth(180)
		self.setMaximumWidth(360)

	def set_file(self, url):
		self._url = url
		self.clear()
		if url is None:
			return
		self._cache.request([url])
		self._show_preview(url)

	def set_settings(self, settings: ThumbnailSettings):
		self._cache.set_settings(settings)
		self.set_file(self._url)

	def _show_preview(self, url):
		if url != self._url:
			return
		pixmap = self._cache.get(url)
		if pixmap is not None:
			self.setPixmap(pixmap)
			self._scale_preview()

	def resizeEvent(self, event):
		super().resizeEvent(event)
		self._scale_preview()

	def _scale_preview(self):
		pixmap = self._cache.get(self._url) if self._url is not None else None
		if pixmap is not None and not self.size().isEmpty():
			self.setPixmap(pixmap.scaled(
				self.contentsRect().size(), Qt.KeepAspectRatio,
				Qt.SmoothTransformation
			))
