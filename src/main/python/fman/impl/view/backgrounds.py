"""
Drawing the background images a theme places, and telling the widgets
above them to stop painting over them.

The Qt half of impl/background.py, which owns the rules and stays
importable without a QApplication. This half owns the pixmaps: loading
them, scaling them, and keeping both so that scrolling a pane does not
re-read and re-scale the same file on every repaint - the same reason
IconProvider caches. See docs/THEMES.md.
"""
from fman.impl.background import TILE, blur_radius, chrome_is_transparent, place
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QColor, QPalette, QPixmap, QRegion
from PyQt5.QtWidgets import QTabBar, QWidget

# The dynamic property that switches a widget's opaque background off in
# styles.qss. A Qt property selector rather than a local stylesheet:
# the Core plugin's pane font zoom replaces FileListView's local
# stylesheet wholesale, so anything written there is erased on the next
# zoom.
TRANSPARENT_PROPERTY = 'fman_background'
GLASS_PROPERTY = 'fman_glass'

def set_transparent(widget, transparent):
	"""
	Turns TRANSPARENT_PROPERTY on or off on `widget` and re-polishes it.
	"""
	set_style_flag(widget, TRANSPARENT_PROPERTY, transparent)

def set_style_flag(widget, name, on):
	"""
	Sets the boolean dynamic property `name` on `widget` and re-polishes it.
	Qt only re-evaluates property selectors on unpolish/polish, so the
	stylesheet would otherwise keep the value the widget was created
	with. Does nothing when the flag is already right, because polishing
	restyles the widget and its children.
	"""
	if bool(widget.property(name)) == bool(on):
		return
	widget.setProperty(name, bool(on))
	widget.style().unpolish(widget)
	widget.style().polish(widget)
	# Polishing does not schedule a repaint, so a visible widget kept its old look.
	widget.update()

def apply_chrome(widget, backgrounds, glass_alpha):
	"""Apply the background-image or glass styling state to chrome."""
	# Avoid painting the palette underneath a translucent stylesheet color.
	widget.setAttribute(Qt.WA_TranslucentBackground, glass_alpha is not None)
	set_transparent(widget, chrome_is_transparent(backgrounds, glass_alpha))
	set_style_flag(widget, GLASS_PROPERTY, glass_alpha is not None)

def glass_free_region(window):
	"""Return the window area not covered by visible, glass-tinted chrome."""
	region = QRegion(window.rect())
	for child in _glass_chrome(window, QWidget):
		# The bars paint their tint; leaving the window tint below would stack it.
		region -= QRegion(child.rect()).translated(child.mapTo(window, QPoint(0, 0)))
	return region

def paint_tab_bar_gaps(painter, window):
	"""Fill the empty end of glass tab rows with the bar's own glass color."""
	# QTabBar does not paint its background under WA_TranslucentBackground, and
	# painting it would stack under the tabs' own tint; so the window fills the gap.
	for bar in _glass_chrome(window, QTabBar):
		gap = QRegion(bar.rect())
		for index in range(bar.count()):
			gap -= QRegion(bar.tabRect(index))
		painter.setClipRegion(gap.translated(bar.mapTo(window, QPoint(0, 0))))
		painter.fillRect(window.rect(), bar.palette().color(QPalette.Window))

def _glass_chrome(window, widget_class):
	return [
		child for child in window.findChildren(widget_class)
		if child.property(GLASS_PROPERTY) and child.isVisible()
	]

def tinted(color, alpha):
	"""
	A copy of QColor `color` with its alpha scaled by `alpha` (0-1): how
	window glass lets the blurred desktop through a theme color. See
	fman.impl.glass.
	"""
	result = QColor(color)
	result.setAlphaF(color.alphaF() * alpha)
	return result

class BackgroundPainter:

	"""
	Draws Backgrounds into a rectangle. One instance is shared by every
	surface (see PAINTER below) so two panes showing the same image hold
	one pixmap between them rather than one each.
	"""

	def __init__(self):
		self._pixmaps = {}
		# Only the most recent scaled result per image is kept. Keying
		# by size as well would grow without bound while the user drags
		# the window edge, which is exactly when the cache matters most.
		self._scaled = {}

	def paint(self, painter, rect, backgrounds):
		"""
		Draws `backgrounds` into `rect` of `painter`'s device, in order,
		so a later entry covers an earlier one. Leaves the painter's
		opacity as it found it.
		"""
		for background in backgrounds:
			pixmap = self._pixmap(background.path)
			if pixmap.isNull():
				continue
			radius = blur_radius(background.blur)
			painter.setOpacity(background.opacity)
			if background.fit == TILE:
				painter.drawTiledPixmap(rect, self._scaled_pixmap(
					background.path, pixmap, pixmap.width(), pixmap.height(),
					radius
				))
			else:
				self._draw(painter, rect, background, pixmap, radius)
		painter.setOpacity(1.0)

	def _draw(self, painter, rect, background, pixmap, radius):
		x, y, width, height = place(
			pixmap.width(), pixmap.height(), rect.width(), rect.height(),
			background.fit, background.anchor
		)
		if width <= 0 or height <= 0:
			return
		painter.drawPixmap(
			rect.x() + x, rect.y() + y,
			self._scaled_pixmap(background.path, pixmap, width, height, radius)
		)

	def _pixmap(self, path):
		# A file Qt cannot decode gives a null QPixmap, which paint()
		# skips - the same outcome as a theme asking for no image, and
		# the reason impl/background.py only checks that the file exists.
		try:
			return self._pixmaps[path]
		except KeyError:
			result = self._pixmaps[path] = QPixmap(path)
			return result

	def _scaled_pixmap(self, path, pixmap, width, height, radius):
		if (width, height) == (pixmap.width(), pixmap.height()) and radius == 0:
			return pixmap
		cached = self._scaled.get(path)
		if cached is not None and cached[:3] == (width, height, radius):
			return cached[3]
		# Qt.IgnoreAspectRatio: place() already decided both dimensions,
		# including the crop that "cover" means. Asking Qt to preserve
		# the ratio here would silently undo that.
		result = pixmap.scaled(
			width, height, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
		)
		if radius > 0:
			result = self._blur(result, radius)
		self._scaled[path] = width, height, radius, result
		return result

	def _blur(self, pixmap, radius):
		width, height = pixmap.width(), pixmap.height()
		downscaled = pixmap.scaled(
			max(1, width // radius), max(1, height // radius),
			Qt.IgnoreAspectRatio, Qt.SmoothTransformation
		)
		# shortcut: downscale/upscale approximates a gaussian;
		# switch to QGraphicsBlurEffect if banding shows.
		return downscaled.scaled(
			width, height, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
		)

# Shared by MainWindow and every FileListView. A module-level instance
# rather than one per widget: the panes of a theme with one wallpaper
# would otherwise hold one copy of it each.
PAINTER = BackgroundPainter()
