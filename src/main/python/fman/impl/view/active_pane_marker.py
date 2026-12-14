"""
Marks the widgets that show which pane is active - its location bar and tab
row - while focus is inside that pane. styles.qss turns the flag into the
file cursor's colour.
"""
from fman.impl.view.backgrounds import set_style_flag
from PyQt5.QtCore import QObject
from PyQt5.QtWidgets import QApplication

ACTIVE_PROPERTY = 'fman_pane_active'

class ActivePaneMarker(QObject):
	"""Sets ACTIVE_PROPERTY on `widgets` while focus is inside `pane`."""
	def __init__(self, pane, widgets):
		# Parented to the pane: deleted with it, which also disconnects the slot.
		super().__init__(pane)
		self._pane = pane
		self._widgets = widgets
		app = QApplication.instance()
		app.focusChanged.connect(self._on_focus_changed)
		# focusChanged only fires on a change; the pane may already hold focus.
		self._apply(app.focusWidget())
	def _on_focus_changed(self, _old, now) -> None:
		self._apply(now)
	def _apply(self, now) -> None:
		active = now is not None and self._pane.isAncestorOf(now)
		for widget in self._widgets:
			set_style_flag(widget, ACTIVE_PROPERTY, active)
