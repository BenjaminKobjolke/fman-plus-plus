"""Run unittest tests with a timeout that fails a hung test process.

unittest has no per-test timeout, and pytest-timeout is not installed in the
system Python. The Tickets Watcher needs a hung test to fail inside its command
limit.
"""

import atexit
import faulthandler
import json
import os
import sys
import threading
import time
import unittest


TEST_TIMEOUT_SECONDS = 120
PROGRESS_INTERVAL_SECONDS = 30
# When set, every failure is appended to this file as one JSON line, so
# run_tests.bat can end its output with a summary the nightly tail keeps.
FAILURES_FILE_ENV = "FMAN_TEST_FAILURES"
PRINT_FAILURES_ARG = "--print-failures"


class TimeoutTestResult(unittest.TextTestResult):
	def startTest(self, test):
		# exit=True ends the process with code 1 and dumps every thread's stack,
		# which includes the hung test's name.
		self.stream.writeln("Running test: {}".format(test.id()))
		self.stream.flush()
		self._test_started_at = time.monotonic()
		self._test_finished = threading.Event()
		self._schedule_progress(test)
		faulthandler.dump_traceback_later(TEST_TIMEOUT_SECONDS, exit=True)
		super().startTest(test)

	def stopTest(self, test):
		self._test_finished.set()
		self._progress_timer.cancel()
		faulthandler.cancel_dump_traceback_later()
		super().stopTest(test)

	def addFailure(self, test, err):
		super().addFailure(test, err)
		self._record_failure("FAIL", test, err)

	def addError(self, test, err):
		super().addError(test, err)
		self._record_failure("ERROR", test, err)

	def addSubTest(self, test, subtest, err):
		super().addSubTest(test, subtest, err)
		if err is not None:
			kind = "FAIL" if issubclass(err[0], test.failureException) else "ERROR"
			self._record_failure(kind, subtest, err)

	def _record_failure(self, kind, test, err):
		# shortcut: a hung test is not recorded because faulthandler ends the
		# process; record it in startTest if the failed module name is not enough.
		path = os.environ.get(FAILURES_FILE_ENV)
		if not path:
			return
		record = {
			"kind": kind,
			"test": test.id(),
			"traceback": self._exc_info_to_string(err, test),
		}
		with open(path, "a", encoding="utf-8") as failures_file:
			failures_file.write(json.dumps(record) + "\n")

	def _schedule_progress(self, test):
		self._progress_timer = threading.Timer(
			PROGRESS_INTERVAL_SECONDS, self._report_progress, (test,)
		)
		self._progress_timer.daemon = True
		self._progress_timer.start()

	def _report_progress(self, test):
		if self._test_finished.is_set():
			return
		elapsed = int(time.monotonic() - self._test_started_at)
		self.stream.writeln(
			"Still running: {} ({}s elapsed)".format(test.id(), elapsed)
		)
		self.stream.flush()
		self._schedule_progress(test)


class TimeoutTestRunner(unittest.TextTestRunner):
	resultclass = TimeoutTestResult


def print_failure_summary(path):
	"""Print the recorded failures, ending with the first one's traceback."""
	try:
		with open(path, encoding="utf-8") as failures_file:
			records = [json.loads(line) for line in failures_file if line.strip()]
	except FileNotFoundError:
		return 0
	if not records:
		return 0
	# A piped stdout on Windows is cp1252 with errors="strict"; a non-Latin
	# traceback would otherwise abort the summary of the run it is meant for.
	sys.stdout.reconfigure(errors="backslashreplace")
	print("==== {} failing test(s) ====".format(len(records)))
	for record in records:
		print("{}: {}".format(record["kind"], record["test"]))
	first = records[0]
	print("---- First failure: {}: {} ----".format(first["kind"], first["test"]))
	print(first["traceback"].rstrip())
	return 0


def main(argv=None):
	if argv is None:
		argv = sys.argv
	# Checked before the exit handler is registered: it would exit with 1.
	if len(argv) == 3 and argv[1] == PRINT_FAILURES_ARG:
		return print_failure_summary(argv[2])
	faulthandler.enable()
	# Registered first so this runs after every other exit handler.
	atexit.register(_skip_interpreter_teardown)
	try:
		return unittest.main(module=None, argv=argv, testRunner=TimeoutTestRunner)
	except SystemExit as exit_request:
		code = exit_request.code
		if code is None:
			_skip_interpreter_teardown.exit_code = 0
		elif isinstance(code, int):
			_skip_interpreter_teardown.exit_code = code
		else:
			_skip_interpreter_teardown.exit_code = 1
		# Imported test modules may register shutdown handlers that destroy Qt
		# objects. Exit before those handlers run, as well as before interpreter
		# teardown, to avoid a native crash after the test summary.
		_skip_interpreter_teardown()


def _skip_interpreter_teardown():
	# Destroying PyQt objects during interpreter teardown can crash in sip
	# (see fman/main.py).
	try:
		for stream in (sys.stdout, sys.stderr):
			if stream is not None:
				try:
					stream.flush()
				except (OSError, ValueError):
					pass
	finally:
		os._exit(_skip_interpreter_teardown.exit_code)


_skip_interpreter_teardown.exit_code = 1


if __name__ == "__main__":
	sys.exit(main(sys.argv))
