"""Turn the open native menus of the recorded fman into one PNG."""

from concurrent.futures import Future
from dataclasses import dataclass
from fman.impl.demo_system_context_menu_windows import MenuObservation, \
	MenuObservationError, MenuPopup, RecordedMenus, Steps
from fman.impl.scripting.window_paint import compose_screen
from functools import reduce
from PyQt5.QtCore import QBuffer, QIODevice, QRect, Qt
from PyQt5.QtGui import QImage, QPixmap
from threading import Thread
from time import monotonic, sleep
from typing import Callable, Optional, Sequence, Tuple

# How long a visible menu may take to paint itself.
_PAINT_SECONDS = 5
_REPAINT_SECONDS = .05

@dataclass(frozen=True)
class WindowImage:
	"""In physical pixels of the virtual screen, whatever the scaling."""
	rect: QRect
	image: QImage

@dataclass(frozen=True)
class MenuCapture:
	png: bytes
	# Where the menus were on the screen, from the root to the innermost one.
	rects: Tuple[QRect, ...]
	@property
	def is_composition(self) -> bool:
		"""Whether several windows were put together, and gaps left empty."""
		return len(self.rects) > 1

def capture_menus(
	menus: RecordedMenus, popups: Sequence[MenuPopup],
	read_image: Callable[[int], Optional[WindowImage]]
) -> Steps[MenuCapture]:
	"""popups are from the root to the innermost one, which is shown above.

	read_image(window) runs in a thread, because it waits for the helper.
	"""
	yield from menus.check_open(popups)
	future: 'Future[Sequence[Optional[WindowImage]]]' = Future()
	def read_images() -> None:
		try:
			future.set_result(_read_painted(popups, read_image))
		except BaseException as error:
			future.set_exception(error)
	# Not an executor, which would wait for a blocked helper at exit.
	Thread(target=read_images, daemon=True).start()
	images = yield from menus.wait_for(
		lambda: future.result() if future.done() else None,
		MenuObservation.CAPTURE_TIMED_OUT
	)
	# Otherwise, a handle may have been used again in the meantime.
	yield from menus.check_open(popups)
	layers = []
	for image in images:
		if image is None:
			raise MenuObservationError(MenuObservation.CAPTURE_FAILED)
		if _is_blank(image.image):
			raise MenuObservationError(MenuObservation.CAPTURE_EMPTY)
		layers.append((image.rect, image.image))
	rects = tuple(rect for rect, _ in layers)
	bounds = reduce(QRect.united, rects)
	background = QPixmap(bounds.size())
	background.fill(Qt.transparent)
	return MenuCapture(
		_encode(compose_screen(background, bounds, layers)), rects
	)

def _read_painted(
	popups: Sequence[MenuPopup],
	read_image: Callable[[int], Optional[WindowImage]]
) -> Sequence[Optional[WindowImage]]:
	"""Windows shows a menu before it has painted all of it."""
	deadline = monotonic() + _PAINT_SECONDS
	previous = None
	while True:
		images = [read_image(popup.window) for popup in popups]
		if None in images or monotonic() > deadline:
			return images
		if images == previous and not any(_is_blank(i.image) for i in images):
			return images
		previous = images
		sleep(_REPAINT_SECONDS)

def _is_blank(image: QImage) -> bool:
	if image.isNull():
		return True
	pixels = image.convertToFormat(QImage.Format_RGB32)
	content = pixels.constBits().asstring(pixels.byteCount())
	return content == content[:4] * (len(content) // 4)

def _encode(pixmap: QPixmap) -> bytes:
	buffer = QBuffer()
	buffer.open(QIODevice.WriteOnly)
	pixmap.save(buffer, 'PNG')
	return bytes(buffer.data())
