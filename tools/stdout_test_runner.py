"""A unittest runner that reports progress of long tests on stdout."""

import sys
import threading
import time
from unittest import TextTestResult, TextTestRunner


class StdoutTestResult(TextTestResult):
	"""Report active tests periodically while keeping unittest's output."""

	progress_interval_seconds = 30

	def startTest(self, test):
		self._test_started_at = time.monotonic()
		self._test_finished = threading.Event()
		super().startTest(test)
		self._schedule_progress(test)

	def stopTest(self, test):
		self._test_finished.set()
		self._progress_timer.cancel()
		super().stopTest(test)

	def _schedule_progress(self, test):
		self._progress_timer = threading.Timer(
			self.progress_interval_seconds, self._report_progress, (test,))
		self._progress_timer.daemon = True
		self._progress_timer.start()

	def _report_progress(self, test):
		if self._test_finished.is_set():
			return
		elapsed = int(time.monotonic() - self._test_started_at)
		self.stream.writeln(
			"Still running: {} ({}s elapsed)".format(test.id(), elapsed))
		self.stream.flush()
		self._schedule_progress(test)


class StdoutTestRunner(TextTestRunner):
	"""Send unittest progress to stdout for the Tickets Watcher timeline."""

	def __init__(self, **kwargs):
		super().__init__(stream=sys.stdout, resultclass=StdoutTestResult, **kwargs)
