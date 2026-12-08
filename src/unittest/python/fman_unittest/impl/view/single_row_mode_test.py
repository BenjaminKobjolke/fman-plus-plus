from fman.impl.view.single_row_mode import SingleRowModeDelegate
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QStyle, QStyleOptionViewItem
from unittest import TestCase
from unittest.mock import Mock


class SingleRowModeDelegateTest(TestCase):
	def setUp(self):
		self.view = Mock()
		self.view.currentIndex.return_value.row.return_value = 3
		self.view.isActiveWindow.return_value = True
		self.view._focus_out_reason = None
		self.delegate = SingleRowModeDelegate(None)
		self.delegate._view = self.view

	def test_current_row_cursor_is_active_while_view_has_focus(self):
		self.view.hasFocus.return_value = True

		self.assert_cursor_state(active=True)

	def test_current_row_cursor_is_muted_after_focus_moves_to_other_pane(self):
		self.view.hasFocus.return_value = False
		self.view._focus_out_reason = Qt.OtherFocusReason

		self.assert_cursor_state(active=False)

	def test_current_row_cursor_is_muted_when_window_loses_focus(self):
		self.view.hasFocus.return_value = False
		self.view.isActiveWindow.return_value = False
		self.view._focus_out_reason = Qt.ActiveWindowFocusReason

		self.assert_cursor_state(active=False)

	def test_popup_keeps_current_row_cursor_active(self):
		self.view.hasFocus.return_value = False
		self.view.isActiveWindow.return_value = True
		self.view._focus_out_reason = Qt.PopupFocusReason

		self.assert_cursor_state(active=True)

	def test_cursor_is_only_drawn_for_current_row(self):
		self.view.hasFocus.return_value = True

		self.assertFalse(self.delegate._should_draw_cursor(self._index(2)))

	def assert_cursor_state(self, active):
		option = QStyleOptionViewItem()
		option.state |= QStyle.State_Active
		self.delegate.adapt_style_option(option, self._index(3))
		self.assertTrue(option.state & QStyle.State_HasFocus)
		self.assertEqual(bool(option.state & QStyle.State_Active), active)
	def _index(self, row):
		index = Mock()
		index.row.return_value = row
		return index
