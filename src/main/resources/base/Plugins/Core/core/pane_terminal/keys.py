"""Translate Qt key events to terminal VT input sequences."""
from PyQt5.QtCore import Qt


CTRL = int(Qt.ControlModifier)
SHIFT = int(Qt.ShiftModifier)
ALT = int(Qt.AltModifier)

_NAVIGATION = {
	'Up': 'A', 'Down': 'B', 'Right': 'C', 'Left': 'D',
	'Home': 'H', 'End': 'F',
}
_TILDE_KEYS = {
	'PageUp': 5, 'PageDown': 6, 'Insert': 2, 'Delete': 3,
}
_FUNCTION_KEYS = {
	'F1': '\x1bOP', 'F2': '\x1bOQ', 'F3': '\x1bOR', 'F4': '\x1bOS',
	'F5': '\x1b[15~', 'F6': '\x1b[17~', 'F7': '\x1b[18~',
	'F8': '\x1b[19~', 'F9': '\x1b[20~', 'F10': '\x1b[21~',
	'F11': '\x1b[23~', 'F12': '\x1b[24~',
}
_PLAIN_KEYS = {
	'Enter': b'\r', 'Backspace': b'\x7f', 'Tab': b'\t', 'Escape': b'\x1b',
}
_KEY_NAMES = {
	Qt.Key_Up: 'Up', Qt.Key_Down: 'Down', Qt.Key_Right: 'Right',
	Qt.Key_Left: 'Left', Qt.Key_Home: 'Home', Qt.Key_End: 'End',
	Qt.Key_PageUp: 'PageUp', Qt.Key_PageDown: 'PageDown',
	Qt.Key_Insert: 'Insert', Qt.Key_Delete: 'Delete',
	Qt.Key_Enter: 'Enter', Qt.Key_Return: 'Enter', Qt.Key_Backspace: 'Backspace',
	Qt.Key_Tab: 'Tab', Qt.Key_Backtab: 'Tab', Qt.Key_Escape: 'Escape',
	**{getattr(Qt, 'Key_F%d' % n): 'F%d' % n for n in range(1, 13)},
}


def vt_sequence(key, modifiers: int, text: str = '') -> bytes:
	"""Encode a key and modifiers as bytes suitable for a VT shell."""
	name = _KEY_NAMES.get(key, key)
	if isinstance(name, int) and 0x41 <= name <= 0x5a:
		name = chr(name)
	if name in _FUNCTION_KEYS:
		return _FUNCTION_KEYS[name].encode()
	if name in _NAVIGATION or name in _TILDE_KEYS:
		return _cursor_sequence(name, _xterm_modifier(modifiers)).encode()
	if name in _PLAIN_KEYS:
		return _PLAIN_KEYS[name]
	letter = _letter_sequence(str(name).lower(), modifiers)
	if letter:
		return letter
	if text:
		data = text.encode('utf-8')
		return b'\x1b' + data if modifiers & ALT else data
	return b''


def _cursor_sequence(name: str, modifier: int) -> str:
	if name in _NAVIGATION:
		final = _NAVIGATION[name]
		if modifier == 1:
			return '\x1b[' + final
		return '\x1b[1;%d%s' % (modifier, final)
	code = _TILDE_KEYS[name]
	if modifier == 1:
		return '\x1b[%d~' % code
	return '\x1b[%d;%d~' % (code, modifier)


def _letter_sequence(letter: str, modifiers: int) -> bytes:
	"""Ctrl+letter as a control byte, Alt+letter with an Esc prefix."""
	if len(letter) != 1 or not 'a' <= letter <= 'z':
		return b''
	if modifiers & CTRL:
		return bytes([ord(letter) - ord('a') + 1])
	if modifiers & ALT:
		return ('\x1b' + letter).encode()
	return b''


def _xterm_modifier(modifiers: int) -> int:
	return 1 + bool(modifiers & SHIFT) + 2 * bool(modifiers & ALT) + \
		4 * bool(modifiers & CTRL)
