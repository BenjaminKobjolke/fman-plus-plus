"""Identity and live visibility for the MainWindow status message."""

from fman.impl.status_message_state import StatusMessageState
from fman.impl.widgets import MainWindow
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication
from unittest import TestCase


class _Clock:
	def __init__(self):
		self.now = 0.0

	def __call__(self):
		return self.now


class StatusMessageStateTest(TestCase):
	def test_snapshot_before_first_message(self):
		clock = _Clock()
		state = StatusMessageState(clock)

		snapshot = state.snapshot('Ready.', False, False)

		self.assertEqual(0, snapshot.message_id)
		self.assertIsNone(snapshot.message_text)
		self.assertIsNone(snapshot.shown_at_ms)
		self.assertEqual(0, snapshot.sampled_at_ms)
		self.assertEqual('Ready.', snapshot.current_text)
		self.assertFalse(snapshot.active)
		self.assertFalse(snapshot.visible)

	def test_each_message_gets_a_new_identity_and_appearance_time(self):
		clock = _Clock()
		state = StatusMessageState(clock)
		state.show('Copied')
		first = state.snapshot('Copied', True, True)

		clock.now = 1.234
		state.show('Copied')
		second = state.snapshot('Copied', True, True)

		self.assertEqual(1, first.message_id)
		self.assertEqual(0, first.shown_at_ms)
		self.assertEqual(2, second.message_id)
		self.assertEqual(1234, second.shown_at_ms)
		self.assertEqual(1234, second.sampled_at_ms)

	def test_clear_preserves_last_message_identity(self):
		clock = _Clock()
		state = StatusMessageState(clock)
		state.show('Copied')
		clock.now = 2.0

		snapshot = state.snapshot('Ready.', False, False)

		self.assertEqual(1, snapshot.message_id)
		self.assertEqual('Copied', snapshot.message_text)
		self.assertEqual(0, snapshot.shown_at_ms)
		self.assertEqual('Ready.', snapshot.current_text)
		self.assertFalse(snapshot.active)
		self.assertFalse(snapshot.visible)


class MainWindowStatusMessageTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.window = MainWindow(None, [], None, None, None, None)
		self.addCleanup(self.window.deleteLater)
		self.window.resize(640, 480)
		self.window.show()
		self.app.processEvents()

	def test_snapshot_reports_current_status_and_clear_keeps_history(self):
		self.window.show_status_message('Copied 2 files')

		shown = self.window.get_status_snapshot()
		self.assertTrue(shown.active)
		self.assertTrue(shown.visible)
		self.assertEqual('Copied 2 files', shown.message_text)
		self.assertEqual('Copied 2 files', shown.current_text)
		self.assertEqual(['Copied 2 files'], self.window.get_status_history())

		self.window.clear_status_message()
		cleared = self.window.get_status_snapshot()
		self.assertFalse(cleared.active)
		self.assertFalse(cleared.visible)
		self.assertEqual(shown.message_id, cleared.message_id)
		self.assertEqual(shown.shown_at_ms, cleared.shown_at_ms)
		self.assertEqual('Copied 2 files', cleared.message_text)
		self.assertEqual('Ready.', cleared.current_text)
		self.assertEqual(['Copied 2 files'], self.window.get_status_history())

	def test_short_timer_restores_idle_text_without_removing_history(self):
		self.window.show_status_message('Brief', 0.02)
		QTest.qWait(60)
		self.app.processEvents()

		snapshot = self.window.get_status_snapshot()
		self.assertFalse(snapshot.active)
		self.assertFalse(snapshot.visible)
		self.assertEqual('Brief', snapshot.message_text)
		self.assertEqual('Ready.', snapshot.current_text)
		self.assertEqual(['Brief'], self.window.get_status_history())

	def test_untimed_message_remains_active(self):
		self.window.show_status_message('Persistent')

		self.assertTrue(self.window.get_status_snapshot().visible)

	def test_replacement_restarts_the_status_timeout(self):
		self.window.show_status_message('First', 30)
		self.assertEqual(30000, self.window._timer.interval())
		self.assertTrue(self.window._timer.isActive())
		self.window.show_status_message('Replacement', 60)

		self.assertEqual(60000, self.window._timer.interval())
		self.assertTrue(self.window._timer.isActive())
		self.assertGreater(self.window._timer.remainingTime(), 30000)

		snapshot = self.window.get_status_snapshot()
		self.assertTrue(snapshot.active)
		self.assertTrue(snapshot.visible)
		self.assertEqual('Replacement', snapshot.message_text)

	def test_replacement_and_repeated_text_get_new_identity(self):
		self.window.show_status_message('Same')
		first = self.window.get_status_snapshot()
		self.window.show_status_message('Other')
		second = self.window.get_status_snapshot()
		self.window.show_status_message('Same')
		third = self.window.get_status_snapshot()

		self.assertGreater(second.message_id, first.message_id)
		self.assertGreater(third.message_id, second.message_id)
		self.assertEqual('Same', third.message_text)
		self.assertEqual(['Same', 'Other', 'Same'], self.window.get_status_history())

	def test_hidden_status_bar_is_not_reported_visible(self):
		self.window.show_status_message('Hidden bar')
		self.window._status_bar.hide()

		snapshot = self.window.get_status_snapshot()

		self.assertTrue(snapshot.active)
		self.assertFalse(snapshot.visible)

	def test_hidden_and_minimized_window_are_not_reported_visible(self):
		self.window.show_status_message('Hidden window')
		self.window.hide()
		self.assertFalse(self.window.get_status_snapshot().visible)

		self.window.show()
		self.window.showMinimized()
		self.app.processEvents()
		self.assertFalse(self.window.get_status_snapshot().visible)
		self.window.showNormal()
		self.app.processEvents()
		self.assertTrue(self.window.get_status_snapshot().visible)

