"""Parse and post Qt input events for demos and UI automation."""

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QContextMenuEvent, QKeyEvent, QKeySequence
from PyQt5.QtWidgets import QApplication

_MODIFIER_MASK = int(
	Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier
	| Qt.KeypadModifier | Qt.GroupSwitchModifier
)
MODIFIERS = {
	'Shift': (Qt.Key_Shift, Qt.ShiftModifier),
	'Ctrl': (Qt.Key_Control, Qt.ControlModifier),
	'Alt': (Qt.Key_Alt, Qt.AltModifier),
	'Meta': (Qt.Key_Meta, Qt.MetaModifier),
}


def parse_chord(chord):
	sequence = QKeySequence(chord)
	if sequence.count() != 1:
		raise ValueError('Not a single key chord: %r' % chord)
	combo = sequence[0]
	return combo & ~_MODIFIER_MASK, Qt.KeyboardModifiers(combo & _MODIFIER_MASK)


def post_chord(target, chord, held_modifiers=Qt.NoModifier):
	key, modifiers = parse_chord(chord)
	modifiers |= held_modifiers
	QApplication.postEvent(target, QKeyEvent(QEvent.KeyPress, key, modifiers))
	QApplication.postEvent(target, QKeyEvent(QEvent.KeyRelease, key, modifiers))


def post_modifier(target, modifier, pressed, held_modifiers=Qt.NoModifier):
	try:
		key, flag = MODIFIERS[modifier]
	except KeyError:
		raise ValueError('Not a supported modifier: %r' % modifier) from None
	QApplication.postEvent(target, QKeyEvent(
		QEvent.KeyPress if pressed else QEvent.KeyRelease,
		key, flag if pressed else held_modifiers,
	))


def post_context_menu(view, reason):
	"""Open the menu of the row under the cursor, like that key or button."""
	point = view.visualRect(view.currentIndex()).center()
	QApplication.postEvent(view.viewport(), QContextMenuEvent(
		reason, point, view.viewport().mapToGlobal(point)))


def post_text(target, text):
	for char in text:
		sequence = QKeySequence(char.upper())
		key = sequence[0] & ~_MODIFIER_MASK if sequence.count() else Qt.Key_unknown
		QApplication.postEvent(
			target, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, char))
		QApplication.postEvent(
			target, QKeyEvent(QEvent.KeyRelease, key, Qt.NoModifier, char))
