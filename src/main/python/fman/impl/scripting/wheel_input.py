"""Validate a wheel request and send its vertical notches within a Qt window."""

from dataclasses import dataclass
from typing import Mapping, cast

from PyQt5.QtCore import QPoint, QPointF, Qt
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtWidgets import QApplication, QWidget

from fman.impl.scripting.config import WHEEL_DEFAULT_STEPS, WHEEL_MAX_STEPS
from fman.impl.util.qt.wheel_zoom import WHEEL_NOTCH


@dataclass(frozen=True)
class WheelRequest:
	"""A window-relative point and a nonzero, signed notch count."""

	x: int
	y: int
	steps: int = WHEEL_DEFAULT_STEPS

	def __post_init__(self) -> None:
		if type(self.x) is not int or type(self.y) is not int:
			raise ValueError('x and y must be integers.')
		if type(self.steps) is not int or not 1 <= abs(self.steps) <= WHEEL_MAX_STEPS:
			raise ValueError(
				f'steps must be a nonzero integer from {-WHEEL_MAX_STEPS} '
				f'through {WHEEL_MAX_STEPS}.')

	@classmethod
	def from_payload(cls, payload: Mapping[str, object]) -> 'WheelRequest':
		# Construction validates the raw JSON values without coercion.
		return cls(
			cast(int, payload.get('x')), cast(int, payload.get('y')),
			cast(int, payload.get('steps', WHEEL_DEFAULT_STEPS)),
		)


def send_wheel(
	window: QWidget, request: WheelRequest, modifiers: Qt.KeyboardModifiers,
) -> None:
	"""Deliver the request on the Qt main thread in notch order."""
	# Check the Python integers before converting them to Qt's bounded QPoint.
	if not (0 <= request.x < window.width() and 0 <= request.y < window.height()):
		raise ValueError('Wheel point is outside the target window.')
	point = QPoint(request.x, request.y)
	child = window.childAt(point) or window
	local = QPointF(child.mapFrom(window, point))
	screen = QPointF(window.mapToGlobal(point))
	angle = QPoint(0, WHEEL_NOTCH if request.steps > 0 else -WHEEL_NOTCH)
	for _ in range(abs(request.steps)):
		QApplication.sendEvent(child, QWheelEvent(
			local, screen, QPoint(), angle, Qt.NoButton, modifiers,
			Qt.NoScrollPhase, False))
