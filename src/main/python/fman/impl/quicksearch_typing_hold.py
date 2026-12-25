"""Keep the typing deadline independent of incoming search results."""

from collections.abc import Callable

from PyQt5.QtCore import QObject, QTimer, Qt


class QuicksearchTypingHold:
	"""Release the displayed rows after a quiet period."""

	def __init__(
		self, parent: QObject, duration_ms: int, release: Callable[[], None]
	) -> None:
		self._timer = QTimer(parent)
		self._timer.setSingleShot(True)
		self._timer.setTimerType(Qt.PreciseTimer)
		self._timer.setInterval(duration_ms)
		self._timer.timeout.connect(release)

	@property
	def active(self) -> bool:
		return self._timer.isActive()

	def restart(self) -> None:
		self._timer.start()

	def stop(self) -> None:
		self._timer.stop()
