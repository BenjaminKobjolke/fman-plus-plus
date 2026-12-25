"""Keep fman from starting anything else while the Windows menu is open."""

from PyQt5.QtCore import QCoreApplication, QEvent, QObject
from types import TracebackType
from typing import Optional, Type

# Not releases: Qt must learn about the end of a click that opened the menu.
_INPUT = frozenset((
	QEvent.KeyPress, QEvent.ShortcutOverride, QEvent.Shortcut,
	QEvent.MouseButtonPress, QEvent.MouseButtonDblClick, QEvent.Wheel,
	QEvent.ContextMenu, QEvent.TouchBegin, QEvent.DragEnter, QEvent.Drop
))

class InputGuard(QObject):
	"""Drops the user's input. Disabling fman's window would also do that, but
	a click on a disabled window does not close the menu."""
	def __enter__(self) -> 'InputGuard':
		QCoreApplication.instance().installEventFilter(self)
		return self
	def __exit__(
		self, exc_type: Optional[Type[BaseException]],
		exc: Optional[BaseException], traceback: Optional[TracebackType]
	) -> None:
		QCoreApplication.instance().removeEventFilter(self)
	def eventFilter(self, watched: QObject, event: QEvent) -> bool:
		return event.type() in _INPUT
