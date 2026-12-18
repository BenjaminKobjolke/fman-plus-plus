from fbs_runtime.platform import is_mac
from fman.impl.util.qt.key_event import QtKeyEvent
from PyQt5.QtCore import Qt
from unittest import TestCase
from unittest.mock import patch

class QtKeyEventTest(TestCase):
	def test_tab(self):
		self.assertTrue(QtKeyEvent(Qt.Key_Tab, 0).matches('Tab'))
	def test_ctrl_shift_backtab_matches_ctrl_shift_tab(self):
		modifier = Qt.MetaModifier if is_mac() else Qt.ControlModifier
		event = QtKeyEvent(Qt.Key_Backtab, modifier | Qt.ShiftModifier)
		self.assertTrue(event.matches('Ctrl+Shift+Tab'))
		self.assertFalse(event.matches('Ctrl+Tab'))
	def test_shift_backtab_matches_shift_tab_not_tab(self):
		event = QtKeyEvent(Qt.Key_Backtab, Qt.ShiftModifier)
		self.assertTrue(event.matches('Shift+Tab'))
		self.assertFalse(event.matches('Tab'))
	def test_ctrl_a(self):
		modifier = Qt.MetaModifier if is_mac() else Qt.ControlModifier
		self.assertTrue(QtKeyEvent(Qt.Key_A, modifier).matches('Ctrl+A'))
	def test_empty(self):
		self.assertFalse(QtKeyEvent(0, 0).matches('a'))
	def test_digit_shortcut_matches_physical_number_row(self):
		# Scan codes are Windows Set 1 codes, so play Windows throughout -
		# including its Ctrl, which on a Mac would be Qt's MetaModifier.
		with patch('fman.impl.util.qt.key_event.is_windows', return_value=True), \
				patch('fman.impl.util.qt.key_event.is_mac', return_value=False):
			for digit, scan_code in enumerate((0x0b, 0x02, 0x03, 0x04, 0x05,
				0x06, 0x07, 0x08, 0x09, 0x0a)):
				with self.subTest(digit=digit):
					self.assertTrue(
						QtKeyEvent(Qt.Key_A, 0, scan_code).matches(
							'Digit%d' % digit
						)
					)
			self.assertFalse(QtKeyEvent(Qt.Key_1, 0, 0x02).matches('Digit2'))
			self.assertTrue(
				QtKeyEvent(Qt.Key_A, Qt.ControlModifier, 0x02).matches(
					'Ctrl+Digit1'
				)
			)
			self.assertFalse(
				QtKeyEvent(Qt.Key_A, 0, 0x02).matches('Ctrl+Digit1')
			)
	def test_digit_shortcut_falls_back_when_scan_code_is_unavailable(self):
		self.assertTrue(QtKeyEvent(Qt.Key_1, 0).matches('Digit1'))
		self.assertTrue(QtKeyEvent(Qt.Key_1, 0, 0).matches('Digit1'))
		self.assertTrue(QtKeyEvent(Qt.Key_1, 0, 0x1e).matches('Digit1'))
	def test_logical_digit_shortcut_keeps_current_meaning(self):
		self.assertTrue(QtKeyEvent(Qt.Key_1, 0, 0x02).matches('1'))
		self.assertFalse(QtKeyEvent(Qt.Key_Exclam, Qt.ShiftModifier, 0x02).matches('1'))
