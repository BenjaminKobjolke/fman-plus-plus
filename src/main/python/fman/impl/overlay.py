"""Tutorial overlay widgets."""

from PyQt5.QtCore import QPoint, QRect, Qt
from PyQt5.QtWidgets import (
	QFrame, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy, QWidget,
	QPushButton, QApplication,
)
from fman.impl.util.qt.arrow_focus import ArrowKeyButtonFocus

OVERLAY_MARGIN = 20

def _overlay_pos(
	window_size, overlay_size, bottom_inset, dialog_rect=None,
	margin=OVERLAY_MARGIN
):
	"""
	Where to put an overlay: hugging the bottom right corner, `bottom_inset`
	pixels (the status bar, when it is shown) above the window's bottom edge.

	The tutorial's overlay used to be centered - right on top of the file list
	it was asking the user to navigate. Down here it is clear of the rows.

	`dialog_rect` is where an open dialog sits in the window, if any. The
	overlay only moves out of its way - to just above the dialog - when the two
	would actually overlap, so that opening the command palette does not make
	the overlay jump for no reason.
	"""
	x = max(window_size.width() - overlay_size.width() - margin, 0)
	y = window_size.height() - overlay_size.height() - bottom_inset - margin
	if dialog_rect is not None \
		and dialog_rect.intersects(QRect(QPoint(x, max(y, 0)), overlay_size)):
		# Raising the overlay would not help: dialogs are windows of their own.
		# Above the dialog, not merely at the top margin: the command palette is
		# centered and tall, so it covers the top right corner as well - which
		# is where the tutorial's bubble used to land on top of it.
		y = dialog_rect.top() - overlay_size.height() - margin
	# Clamping to 0 keeps the overlay's title and the beginning of its text on
	# screen - when it is taller than the window, and when a dialog leaves no
	# room above it either. The latter still overlaps; there is nowhere to go.
	return QPoint(x, max(y, 0))

class Overlay(QFrame):

	"""
	The tutorial's speech bubble. `takes_focus` decides who owns the keyboard
	while it is up: with it off (the default) the directory pane keeps focus,
	so the user can carry out the step's instructions - navigate, press Tab,
	press F5 - and the overlay's buttons are mouse-only. With it on, the
	last button (the affirmative one, by convention) starts focused, the arrow
	keys move between the buttons and Enter activates the focused one - for
	steps whose only remaining action is "go on".
	"""

	def __init__(self, parent, html, buttons=None, takes_focus=False):
		super().__init__(parent)
		self._takes_focus = takes_focus
		self._default_button = None
		self._focusable_buttons = []
		self._arrow_key_button_focus = ArrowKeyButtonFocus(
			lambda: self._focusable_buttons
		)
		self._focus_before_show = None

		self.setFrameShape(QFrame.Box)
		self.setFrameShadow(QFrame.Raised)
		self.setFocusPolicy(Qt.NoFocus)

		layout = QVBoxLayout()
		layout.setContentsMargins(20, 20, 20, 20)

		self.label = QLabel(self)
		self.label.setWordWrap(True)
		self.label.setText(html)

		# The following two lines prevent the label from being "cut off" at the
		# bottom under some circumstances:
		layout.setSizeConstraint(layout.SetMinAndMaxSize)
		self.label.setSizePolicy(
			QSizePolicy.MinimumExpanding, QSizePolicy.Minimum
		)

		layout.addWidget(self.label)

		if buttons:
			button_container = QWidget(self)
			button_layout = QHBoxLayout()
			for button_label, action in buttons:
				button = QPushButton(button_label, button_container)
				button.clicked.connect(lambda *_, action=action: action())
				if takes_focus:
					button.setFocusPolicy(Qt.StrongFocus)
					# Enter activates whichever button has focus. Qt draws that
					# one as the default button, so the user can see where
					# Enter would go.
					button.setAutoDefault(True)
					button.installEventFilter(self._arrow_key_button_focus)
					self._focusable_buttons.append(button)
				else:
					# Prevent button from stealing focus from the directory
					# pane:
					button.setFocusPolicy(Qt.NoFocus)
				button_layout.addWidget(button)
				self._default_button = button
			if takes_focus:
				# The affirmative button is the one Enter hits to begin with.
				self._default_button.setDefault(True)
			button_container.setLayout(button_layout)
			layout.addWidget(button_container)

		self.setLayout(layout)
	def showEvent(self, event):
		super().showEvent(event)
		if self._takes_focus and self._default_button is not None:
			self._focus_before_show = QApplication.focusWidget()
			self._default_button.setFocus(Qt.OtherFocusReason)
	def close(self):
		self._restore_focus()
		self.setParent(None)
	def _restore_focus(self):
		if self._focus_before_show is None:
			return
		try:
			# Hand the keyboard back to the directory pane, so the next tour
			# step's instructions ("press Tab", "type its name") reach it:
			self._focus_before_show.setFocus(Qt.OtherFocusReason)
		except RuntimeError:
			# The widget that had focus is gone - it was a dialog that has
			# since been closed. Qt then picks the next focus target itself.
			pass
		self._focus_before_show = None
