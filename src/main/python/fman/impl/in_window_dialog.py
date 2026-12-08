"""Show dialogs inside the main window, which modal dialogs lock (upstream #125)."""

from PyQt5.QtCore import QEvent, QEventLoop, QObject, Qt, pyqtSignal
from PyQt5.QtWidgets import QApplication, QFrame
from PyQt5 import sip
from fman.impl.frameless_dialog import make_frameless


class QuicksearchHandoff:
	def __init__(self, scrim, dialog, previous_focus, resize_filter):
		self.scrim = scrim
		self.dialog = dialog
		self.previous_focus = previous_focus
		self.resize_filter = resize_filter


def exec_in_window(dialog, parent, handoff=None):
	previous_focus = (
		handoff.previous_focus if handoff else QApplication.focusWidget()
	)
	make_frameless(dialog)
	# Set the property before reparenting so Qt polishes with the dialog style.
	dialog.setParent(parent, Qt.SubWindow)
	# A modal native child makes Qt disable the main window around the dialog.
	dialog.setModal(False)
	dialog.setAutoFillBackground(True)
	scrim = handoff.scrim if handoff else Scrim(parent)
	scrim.clicked.connect(dialog.reject)
	dialog.adjustSize()
	if handoff:
		old_dialog = handoff.dialog
		old_top = old_dialog.y()
		center_x = old_dialog.x() + old_dialog.width() // 2
		resize_filter = handoff.resize_filter
		old_dialog.removeEventFilter(resize_filter)
		resize_filter.set_dialog(dialog)
		parent.installEventFilter(resize_filter)
		dialog.installEventFilter(resize_filter)
	else:
		old_dialog = None
		_position(dialog, parent)
		resize_filter = _ResizeFilter(parent, scrim, dialog)
		parent.installEventFilter(resize_filter)
		dialog.installEventFilter(resize_filter)
	event_loop = QEventLoop()
	dialog.finished.connect(event_loop.quit)
	switched = False
	if hasattr(dialog, 'switching'):
		def on_switching():
			nonlocal switched
			switched = True
			event_loop.quit()
		dialog.switching.connect(on_switching)
	try:
		scrim.show()
		scrim.raise_()
		if handoff:
			dialog.move(max(0, center_x - dialog.width() // 2), old_top)
		dialog.show()
		dialog.raise_()
		dialog.setFocus()
		if old_dialog:
			old_dialog.close_for_switch()
		event_loop.exec()
	finally:
		if old_dialog:
			old_dialog.deleteLater()
		if not switched:
			dialog.removeEventFilter(resize_filter)
			parent.removeEventFilter(resize_filter)
			scrim.close()
			if previous_focus is not None and not sip.isdeleted(previous_focus):
				previous_focus.setFocus()
	return dialog.result(), QuicksearchHandoff(
		scrim, dialog, previous_focus, resize_filter
	) if switched else None


def _position(dialog, parent):
	dialog.move(
		max(0, (parent.width() - dialog.width()) // 2),
		max(0, (parent.height() - dialog.height()) // 2),
	)


class _ResizeFilter(QObject):
	def __init__(self, parent, scrim, dialog):
		super().__init__()
		self._parent = parent
		self._scrim = scrim
		self._dialog = dialog
	def set_dialog(self, dialog):
		self._dialog = dialog
	def eventFilter(self, watched, event):
		if event.type() == QEvent.Resize:
			if watched is self._parent:
				self._scrim.setGeometry(self._parent.rect())
			if watched is self._parent or watched is self._dialog:
				_position(self._dialog, self._parent)
		return False


class Scrim(QFrame):
	"""
	Dims the main window while a dialog is open, so the dialog reads against the
	file list instead of competing with it. Its color - and thus how strong the
	dim is, in the alpha byte - is the theme's `scrim_bg`.
	"""

	clicked = pyqtSignal()

	def __init__(self, parent):
		super().__init__(parent)
		self.setFocusPolicy(Qt.NoFocus)
		self.setGeometry(parent.rect())
		self.raise_()
	def close(self):
		self.setParent(None)
	def mousePressEvent(self, event):
		self.clicked.emit()
