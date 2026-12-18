from fman.impl.shortcut_capture import format_key_event
from PyQt5.QtCore import Qt
from unittest import TestCase
from unittest.mock import patch

class FormatKeyEventTest(TestCase):

	"""
	What is written here is parsed back by QKeySequence and compared to the live
	key event (fman/impl/util/qt/key_event.py), so the spelling has to be the
	one that comparison expects.
	"""

	def test_a_bare_key(self):
		self.assertEqual('M', format_key_event(Qt.Key_M, Qt.NoModifier))
	# Windows names: on Mac, ControlModifier is Cmd (see MacTest below).
	@patch('fman.impl.shortcut_capture.PLATFORM', 'Windows')
	def test_modifiers_come_in_one_canonical_order(self):
		# Always the same order, so two captures of the same combination
		# compare equal as strings - which is how bindings are compared.
		self.assertEqual(
			'Ctrl+Alt+Shift+P',
			format_key_event(
				Qt.Key_P,
				Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier
			)
		)
	def test_return_is_spelled_enter(self):
		# QKeySequence would say 'Return'; QtKeyEvent.matches aliases the two,
		# and fman's own files say 'Enter'.
		self.assertEqual('Enter', format_key_event(Qt.Key_Return, Qt.NoModifier))
		self.assertEqual('Enter', format_key_event(Qt.Key_Enter, Qt.NoModifier))
	def test_page_keys_use_fmans_short_names(self):
		self.assertEqual(
			'PgDown', format_key_event(Qt.Key_PageDown, Qt.NoModifier)
		)
		self.assertEqual('PgUp', format_key_event(Qt.Key_PageUp, Qt.NoModifier))
	def test_the_numpad_is_prefixed(self):
		self.assertEqual(
			'Num+Down',
			format_key_event(Qt.Key_Down, Qt.KeypadModifier)
		)
	def test_function_keys(self):
		self.assertEqual('F5', format_key_event(Qt.Key_F5, Qt.NoModifier))
	def test_physical_number_row_keys_use_digit_names(self):
		digit_for_scan_code = {
			0x0b: '0', 0x02: '1', 0x03: '2', 0x04: '3', 0x05: '4',
			0x06: '5', 0x07: '6', 0x08: '7', 0x09: '8', 0x0a: '9',
		}
		with patch(
			'fman.impl.shortcut_capture.digit_for_scan_code',
			side_effect=digit_for_scan_code.get
		):
			for digit, scan_code in enumerate((0x0b, 0x02, 0x03, 0x04, 0x05,
				0x06, 0x07, 0x08, 0x09, 0x0a)):
				with self.subTest(digit=digit):
					self.assertEqual(
						'Digit%d' % digit,
						format_key_event(Qt.Key_A, Qt.NoModifier, scan_code)
					)
	@patch('fman.impl.shortcut_capture.PLATFORM', 'Windows')
	def test_unmapped_scan_code_keeps_existing_formatting(self):
		self.assertEqual(
			'Ctrl+M', format_key_event(Qt.Key_M, Qt.ControlModifier, 0)
		)

class MacTest(TestCase):

	"""
	Qt reports Cmd as ControlModifier and Ctrl as MetaModifier on Mac; the
	binding files use the physical names.
	"""

	def test_control_modifier_is_cmd(self):
		with patch('fman.impl.shortcut_capture.PLATFORM', 'Mac'):
			self.assertEqual(
				'Cmd+P', format_key_event(Qt.Key_P, Qt.ControlModifier)
			)
	def test_meta_modifier_is_ctrl(self):
		with patch('fman.impl.shortcut_capture.PLATFORM', 'Mac'):
			self.assertEqual(
				'Ctrl+P', format_key_event(Qt.Key_P, Qt.MetaModifier)
			)
