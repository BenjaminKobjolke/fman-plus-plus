from fman.impl.model import icon_tint
from fman.impl.model.icon_tint import tint_icon, tint_image, \
	_TINTED_ICONS_MAX
from PyQt5.QtGui import QColor, QImage
from unittest import TestCase
from unittest.mock import MagicMock, patch

_GREEN = '#00ff41'

def _image(*pixels):
	"""
	A 1-row ARGB32 image of `pixels`, each an (r, g, b, a) tuple. QImage
	needs no QApplication, which is the whole reason the tint math lives
	apart from icon_provider's QIcon and QPixmap.
	"""
	result = QImage(len(pixels), 1, QImage.Format_ARGB32)
	for x, (r, g, b, a) in enumerate(pixels):
		result.setPixelColor(x, 0, QColor(r, g, b, a))
	return result

def _pixel(image, x=0):
	return image.convertToFormat(QImage.Format_ARGB32).pixelColor(x, 0)

class TintImageTest(TestCase):

	"""
	Recoloring an icon: the tint's hue everywhere, each pixel's own
	brightness and alpha kept.
	"""

	def test_transparent_pixel_stays_transparent(self):
		# The icons are mostly transparent, so getting this wrong would draw
		# a solid colored square per file rather than an icon.
		result = tint_image(_image((255, 255, 255, 0)), _GREEN)
		self.assertEqual(0, _pixel(result).alpha())
	def test_white_pixel_takes_the_color(self):
		result = tint_image(_image((255, 255, 255, 255)), _GREEN)
		self.assertEqual(QColor(_GREEN).getRgb(), _pixel(result).getRgb())
	def test_black_pixel_stays_black(self):
		# Multiply by zero brightness. This is what keeps an icon's outlines
		# and shadows rather than flooding them with the tint.
		result = tint_image(_image((0, 0, 0, 255)), _GREEN)
		self.assertEqual((0, 0, 0), _pixel(result).getRgb()[:3])
	def test_opacity_is_kept(self):
		result = tint_image(_image((255, 255, 255, 128)), _GREEN)
		self.assertEqual(128, _pixel(result).alpha())
	def test_a_saturated_pixel_of_another_hue_takes_the_tint(self):
		# The regression the desaturating pass exists for: multiplying a blue
		# icon by a green tint directly cancels both channels to near-black.
		# Material's icons are saturated, so this is the common case, not an
		# edge case.
		result = tint_image(_image((0, 0, 255, 255)), _GREEN)
		self.assertEqual(QColor(_GREEN).hue(), _pixel(result).hue())
		self.assertGreater(_pixel(result).value(), 0)
	def test_brightness_is_kept_relative(self):
		# A brighter source pixel must stay the brighter of the two, or the
		# icon's shading is gone even though its color is right.
		result = tint_image(
			_image((64, 64, 64, 255), (192, 192, 192, 255)), _GREEN
		)
		self.assertLess(_pixel(result, 0).value(), _pixel(result, 1).value())
	def test_the_source_image_is_not_modified(self):
		# tint_image paints on a converted copy. QImage is implicitly shared,
		# so painting on the original would reach the caller's icon too.
		image = _image((255, 255, 255, 255))
		tint_image(image, _GREEN)
		self.assertEqual((255, 255, 255), _pixel(image).getRgb()[:3])

class _StubIcon:
	def __init__(self, key):
		self._key = key
	def cacheKey(self):
		return self._key
	def pixmap(self, *_size):
		return MagicMock()

class TintIconCacheTest(TestCase):

	"""tint_icon's cache; QIcon and QPixmap are stubbed, they need a QApplication."""

	def test_same_icon_and_color_tints_once(self):
		icon = _StubIcon(1)
		self.assertIs(tint_icon(icon, _GREEN), tint_icon(icon, _GREEN))
		self.assertEqual(1, self.tint_image.call_count)
	def test_another_color_tints_again(self):
		icon = _StubIcon(1)
		tint_icon(icon, _GREEN)
		tint_icon(icon, '#ff0000')
		self.assertEqual(2, self.tint_image.call_count)
	def test_cache_evicts_the_least_recently_used(self):
		for key in range(_TINTED_ICONS_MAX + 1):
			tint_icon(_StubIcon(key), _GREEN)
		self.assertEqual(_TINTED_ICONS_MAX, len(icon_tint._tinted_icons))
		tint_icon(_StubIcon(0), _GREEN)
		self.assertEqual(_TINTED_ICONS_MAX + 2, self.tint_image.call_count)
	def setUp(self):
		super().setUp()
		icon_tint._tinted_icons.clear()
		self.addCleanup(icon_tint._tinted_icons.clear)
		for name in ('QIcon', 'QPixmap'):
			patcher = patch.object(icon_tint, name)
			patcher.start()
			self.addCleanup(patcher.stop)
		# A fresh object per call, as QIcon(...) would return.
		icon_tint.QIcon.side_effect = lambda *_: object()
		patcher = patch.object(icon_tint, 'tint_image')
		self.tint_image = patcher.start()
		self.addCleanup(patcher.stop)
