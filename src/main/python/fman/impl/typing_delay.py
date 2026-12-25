"""
How long a search waits for a pause in typing. Shared by the live filter and
the Core plugin's @ and # popups.
"""
from fman import load_json
from fman.impl.model.icon_provider import SETTINGS_FILE
from PyQt5.QtCore import QObject, Qt, QTimer
from PyQt5.QtGui import QKeyEvent
from typing import Callable

TYPING_DELAY_KEY = 'typing_delay_ms'
DEFAULT_TYPING_DELAY_MS = 150

def typing_delay_ms() -> int:
	"""The configured delay in milliseconds, where 0 means no delay."""
	value = load_json(SETTINGS_FILE, default={}).get(TYPING_DELAY_KEY)
	# Not isinstance: a bool is an int, but true is no delay.
	if type(value) is int and value >= 0:
		return value
	return DEFAULT_TYPING_DELAY_MS

def is_plain_text(event: QKeyEvent) -> bool:
	"""Whether the key types a visible character, so not Space or Ctrl+C."""
	command_modifiers = Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier
	return bool(event.text().strip()) and event.text().isprintable() \
		and not event.modifiers() & command_modifiers

class TypingDelay(QTimer):
	"""Hands typed text to `apply` once typing pauses, empty text at once."""
	def __init__(self, parent: QObject, apply: Callable[[str], None]):
		super().__init__(parent)
		self._apply = apply
		self._text = ''
		self.setSingleShot(True)
		self.timeout.connect(self._apply_text)
	def on_text_changed(self, text: str) -> None:
		self._text = text
		delay = typing_delay_ms()
		if text and delay:
			self.start(delay)
		else:
			self._apply_text()
	def flush(self) -> None:
		if self.isActive():
			self._apply_text()
	def _apply_text(self) -> None:
		self.stop()
		self._apply(self._text)
