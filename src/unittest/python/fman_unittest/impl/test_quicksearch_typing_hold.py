"""Exercise the Quicksearch dialog's single-shot typing timer."""

from unittest import TestCase
from unittest.mock import patch

from PyQt5.QtCore import QEventLoop, QTimer, Qt
from PyQt5.QtTest import QSignalSpy
from PyQt5.QtWidgets import QApplication, QWidget

from fman.impl.quicksearch_typing_hold import QuicksearchTypingHold


class QuicksearchTypingHoldTest(TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self) -> None:
		self.parent = QWidget()
		self.addCleanup(self.parent.close)
		self.released = []
		self.hold = QuicksearchTypingHold(
			self.parent, 25, lambda: self.released.append(True)
		)
		self.addCleanup(self.hold.stop)

	def test_restart_uses_a_single_precise_timer_owned_by_the_dialog(self) -> None:
		timer = self.parent.findChild(QTimer)
		self.assertIsNotNone(timer)
		self.assertTrue(timer.isSingleShot())
		self.assertEqual(Qt.PreciseTimer, timer.timerType())
		self.assertFalse(self.hold.active)
		with patch.object(timer, 'start', wraps=timer.start) as start:
			self.hold.restart()
			self.hold.restart()
			self.assertEqual(2, start.call_count)
		self.assertTrue(self.hold.active)
		self.assertEqual(25, timer.interval())
		self.assertEqual([], self.released)

	def test_expiry_runs_once_and_stop_cancels_the_next_release(self) -> None:
		timer = self.parent.findChild(QTimer)
		expired = QSignalSpy(timer.timeout)
		self.hold.restart()
		self.assertTrue(expired.wait(1000))
		self.assertFalse(self.hold.active)
		self.hold.restart()
		self.hold.stop()
		loop = QEventLoop()
		QTimer.singleShot(100, loop.quit)
		loop.exec()
		self.assertEqual(1, len(expired))
		self.assertEqual([True], self.released)
