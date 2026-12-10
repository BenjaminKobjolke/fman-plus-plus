"""
Recoloring an icon set's icons to the color a theme asks for.

Split from icon_provider.py so the pixel work can be tested: everything
here is QImage, which needs no QApplication, while the QPixmap and QIcon
the file list actually draws do. That is the same seam _load_icon already
was - see icon_provider._load_icon and docs/ICONS.md.

The recolor keeps each icon's own light and dark areas instead of flooding
it with one flat color, so a Material icon still reads as itself under a
theme's tint rather than becoming a silhouette.

tint_icon is the thin QIcon wrapper around tint_image and, like _load_icon,
needs a QApplication, so its pixel work is tested through tint_image.
"""
from collections import OrderedDict
from PyQt5.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from threading import Lock

# What a tinted icon is rasterized at. An untinted QIcon(path) lets Qt's SVG
# engine redraw at whatever size the view asks for; a tint has to pick one
# size and let Qt scale from there. 128 leaves headroom over MAX_ICON_SIZE
# (64) for HiDPI screens, which ask for twice the logical size.
TINT_RENDER_SIZE = 128

def tint_image(image, color):
	"""
	`image` recolored to `color`, keeping each pixel's own brightness and its
	own alpha: a transparent pixel stays transparent, a dark one stays dark,
	a bright one takes the color fully.

	Three QPainter passes rather than a Python loop over the pixels. A single
	directory listing can show dozens of distinct icons, and at
	TINT_RENDER_SIZE each one is 16k pixels - a per-pixel round trip through
	Python would be paid on every one of them.
	"""
	# Convert away from premultiplied alpha *before* going to grayscale:
	# Grayscale8 reads the raw RGB channels, and in a premultiplied image a
	# half-transparent bright pixel is stored dark. Skipping this hop darkens
	# every antialiased edge.
	gray = image.convertToFormat(QImage.Format_ARGB32) \
		.convertToFormat(QImage.Format_Grayscale8) \
		.convertToFormat(QImage.Format_ARGB32_Premultiplied)
	painter = QPainter(gray)
	try:
		# Multiply against a gray image is what preserves the shading: the
		# result is the color scaled by each pixel's brightness. Desaturating
		# first is what makes it a recolor rather than a darkening - multiply
		# a blue icon by green directly and both channels cancel to mud.
		painter.setCompositionMode(QPainter.CompositionMode_Multiply)
		painter.fillRect(gray.rect(), QColor(color))
		# Grayscale8 has no alpha channel, so the conversion above made the
		# whole image opaque. Put the original's coverage back.
		painter.setCompositionMode(QPainter.CompositionMode_DestinationIn)
		painter.drawImage(0, 0, image)
	finally:
		# An unfinished QPainter on a QImage warns at garbage-collection time
		# and leaves the image unusable, so end it even if a pass raises.
		painter.end()
	return gray

# Bounded because the shell hands out a new QIcon (new cacheKey) for every
# folder on every listing, so old keys are never asked for again.
_TINTED_ICONS_MAX = 256
_tinted_icons = OrderedDict()
_tinted_icons_lock = Lock()

def tint_icon(icon, color):
	"""`icon` recolored to `color`, cached because the model asks on every repaint."""
	key = (icon.cacheKey(), QColor(color).rgba())
	# The view asks from the GUI thread, _load_icon from the icon workers.
	with _tinted_icons_lock:
		if key in _tinted_icons:
			_tinted_icons.move_to_end(key)
			return _tinted_icons[key]
	image = icon.pixmap(TINT_RENDER_SIZE, TINT_RENDER_SIZE).toImage()
	result = QIcon(QPixmap.fromImage(tint_image(image, color)))
	with _tinted_icons_lock:
		_tinted_icons[key] = result
		if len(_tinted_icons) > _TINTED_ICONS_MAX:
			_tinted_icons.popitem(last=False)
	return result
