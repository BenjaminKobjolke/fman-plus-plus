"""Minimization support for progress, search and transfer queue windows."""

from dataclasses import dataclass
from fman.impl.util.qt.thread import run_in_main_thread
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QApplication, QPushButton, QShortcut, QStyle, \
	QToolButton

MINIMIZE_KEY = 'Ctrl+M'


@dataclass(frozen=True)
class ToolWindowOptions:
	keeps_focus: bool = False
	minimizable: bool = False
	icon: object = None
	progress_in_bytes: bool = False

	@classmethod
	def of(cls, task):
		return cls(
			keeps_focus=getattr(task, 'keeps_focus', False),
			minimizable=getattr(task, 'minimizable', False),
			icon=getattr(task, 'icon', None),
			progress_in_bytes=getattr(task, 'progress_in_bytes', False)
		)


def minimize_key_text():
	return QKeySequence(MINIMIZE_KEY).toString(QKeySequence.NativeText)


def minimize_button(dialog, on_click):
	button = QPushButton('–', dialog)
	button.setObjectName('tool-window-minimize')
	button.setFocusPolicy(Qt.TabFocus)
	button.setToolTip('Minimize (%s)' % minimize_key_text())
	button.clicked.connect(on_click)
	# A shortcut gets the key before the focused input or list does.
	QShortcut(QKeySequence(MINIMIZE_KEY), dialog).activated.connect(on_click)
	return button


def minimize_button_side(button):
	return max(button.sizeHint().width(), button.sizeHint().height())


def place_minimize_button(dialog, button):
	side = minimize_button_side(button)
	right = dialog.style().pixelMetric(QStyle.PM_LayoutRightMargin, None, dialog)
	top = dialog.style().pixelMetric(QStyle.PM_LayoutTopMargin, None, dialog)
	button.setGeometry(dialog.width() - side - right, top, side, side)


class ToolWindows:
	"""Tracks open tool windows and their minimized status buttons."""

	def __init__(self, status_bar):
		self._status_bar = status_bar
		self._windows = {}
		self._next_shown = 0

	def register(self, dialog, minimizable):
		if minimizable:
			self._windows[dialog] = {'shown': 0, 'minimized': None}

	def shown(self, dialog):
		window = self._windows.get(dialog)
		if window is not None:
			self._next_shown += 1
			window['shown'] = self._next_shown

	@run_in_main_thread
	def minimize(self, dialog, title, icon=None):
		window = self._windows[dialog]
		if window['minimized'] is not None:
			return
		button = QToolButton(self._status_bar)
		button.setToolButtonStyle(Qt.ToolButtonIconOnly)
		button.setAutoRaise(True)
		button.setToolTip(title)
		style = QApplication.style()
		button.setIcon(icon if icon is not None else style.standardIcon(
			QStyle.SP_FileDialogDetailedView
		))
		button.clicked.connect(lambda: self.restore(dialog))
		window['minimized'] = (title, button)
		self._status_bar.addPermanentWidget(button)
		dialog.hide()

	@run_in_main_thread
	def restore(self, dialog):
		window = self._windows.get(dialog)
		if window is None or window['minimized'] is None:
			return
		self._remove_button(window)
		dialog.show()

	@run_in_main_thread
	def remove(self, dialog):
		window = self._windows.pop(dialog, None)
		if window is not None:
			self._remove_button(window)

	def minimized(self):
		return [
			(dialog, window['minimized'][0])
			for dialog, window in self._windows.items()
			if window['minimized'] is not None
		]

	def visible_minimizable(self):
		visible = [
			(dialog, window['shown'])
			for dialog, window in self._windows.items()
			if dialog.isVisible()
		]
		return max(visible, key=lambda item: item[1])[0] if visible else None

	def _remove_button(self, window):
		if window['minimized'] is None:
			return
		button = window['minimized'][1]
		self._status_bar.removeWidget(button)
		button.setParent(None)
		button.deleteLater()
		window['minimized'] = None
