"""Check that the shared unittest runner propagates failures and kills hangs."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from unittest_with_timeout import FAILURES_FILE_ENV


def run_runner(tools_directory, tests_directory, test_name, failures_file=None):
	code = (
		"import sys; "
		f"sys.path.insert(0, {str(tools_directory)!r}); "
		"import unittest_with_timeout; "
		"unittest_with_timeout.TEST_TIMEOUT_SECONDS = 2; "
		"unittest_with_timeout.PROGRESS_INTERVAL_SECONDS = 0.5; "
		f"unittest_with_timeout.main(['runner', 'discover', "
		f"'-s', {str(tests_directory)!r}, "
		f"'-k', {test_name!r}])"
	)
	env = None
	if failures_file is not None:
		env = dict(os.environ, **{FAILURES_FILE_ENV: str(failures_file)})
	started = time.monotonic()
	result = subprocess.run(
		[sys.executable, "-c", code],
		stdin=subprocess.DEVNULL,
		capture_output=True,
		text=True,
		timeout=60,
		env=env,
	)
	return result, time.monotonic() - started


def run_print_failures(tools_directory, failures_file):
	return subprocess.run(
		[
			sys.executable,
			str(tools_directory / "unittest_with_timeout.py"),
			"--print-failures",
			str(failures_file),
		],
		stdin=subprocess.DEVNULL,
		capture_output=True,
		text=True,
		timeout=60,
	)


def read_records(failures_file):
	if not failures_file.exists():
		return []
	lines = failures_file.read_text(encoding="utf-8").splitlines()
	return [json.loads(line) for line in lines if line.strip()]


def check_failure_summary(tools_directory, tests_directory):
	failures_file = tests_directory / "failures.jsonl"

	run_runner(tools_directory, tests_directory, "test_passes", failures_file)
	assert read_records(failures_file) == []

	result, _ = run_runner(
		tools_directory, tests_directory, "test_fails", failures_file
	)
	assert result.returncode == 1, result.stdout + result.stderr
	records = read_records(failures_file)
	assert len(records) == 1, records
	assert records[0]["kind"] == "FAIL", records
	assert records[0]["test"].endswith("SampleTest.test_fails"), records
	assert "expected failure" in records[0]["traceback"], records

	run_runner(tools_directory, tests_directory, "test_errors", failures_file)
	records = read_records(failures_file)
	assert [record["kind"] for record in records] == ["FAIL", "ERROR"], records
	assert "boom" in records[1]["traceback"], records

	result = run_print_failures(tools_directory, failures_file)
	assert result.returncode == 0, result.stdout + result.stderr
	assert "==== 2 failing test(s) ====" in result.stdout, result.stdout
	tail = result.stdout.strip().splitlines()[-6:]
	assert any(
		"First failure: FAIL: " in line and line.endswith("test_fails ----")
		for line in tail
	), tail
	assert "expected failure" in "\n".join(tail), tail

	result = run_print_failures(tools_directory, tests_directory / "missing.jsonl")
	assert result.returncode == 0, result.stdout + result.stderr
	assert result.stdout == "", result.stdout


def check_unittest_with_timeout():
	tools_directory = Path(__file__).resolve().parent
	with tempfile.TemporaryDirectory(prefix="unittest-timeout-") as temporary:
		tests_directory = Path(temporary)
		(tests_directory / "test_sample.py").write_text(
			"import time\n"
			"import unittest\n\n"
			"class SampleTest(unittest.TestCase):\n"
			"    def test_passes(self):\n"
			"        self.assertTrue(True)\n\n"
			"    def test_fails(self):\n"
			"        self.fail('expected failure ☃')\n\n"
			"    def test_errors(self):\n"
			"        raise RuntimeError('boom')\n\n"
			"    def test_sleeps(self):\n"
			"        time.sleep(30)\n",
			encoding="utf-8",
		)

		result, _ = run_runner(tools_directory, tests_directory, "test_passes")
		assert result.returncode == 0, result.stdout + result.stderr

		result, _ = run_runner(tools_directory, tests_directory, "test_fails")
		assert result.returncode == 1, result.stdout + result.stderr

		result, elapsed = run_runner(tools_directory, tests_directory, "test_sleeps")
		assert result.returncode != 0, result.stdout + result.stderr
		assert "Timeout" in result.stderr, result.stdout + result.stderr
		assert "test_sleeps" in result.stderr, result.stdout + result.stderr
		assert "Running test: test_sample.SampleTest.test_sleeps" in result.stderr, (
			result.stdout + result.stderr
		)
		assert "Still running: test_sample.SampleTest.test_sleeps" in result.stderr, (
			result.stdout + result.stderr
		)
		assert elapsed < 30, f"The sleeping test ran for {elapsed:.1f} seconds"

		check_failure_summary(tools_directory, tests_directory)

	with tempfile.TemporaryDirectory(prefix="unittest-teardown-") as temporary:
		tests_directory = Path(temporary)
		(tests_directory / "test_teardown_sample.py").write_text(
			"import os\n"
			"import unittest\n\n"
			"class TeardownCrash:\n"
			"    def __del__(self, exit_process=os._exit):\n"
			"        exit_process(3)\n\n"
			"teardown_crash = TeardownCrash()\n\n"
			"class TeardownTest(unittest.TestCase):\n"
			"    def test_passes(self):\n"
			"        self.assertTrue(True)\n",
			encoding="utf-8",
		)

		result, _ = run_runner(tools_directory, tests_directory, "test_passes")
		# Exit 3 means interpreter teardown ran.
		assert result.returncode == 0, result.stdout + result.stderr
		assert "OK" in result.stdout + result.stderr, result.stdout + result.stderr

	with tempfile.TemporaryDirectory(prefix="unittest-atexit-") as temporary:
		tests_directory = Path(temporary)
		(tests_directory / "test_atexit_sample.py").write_text(
			"import atexit\n"
			"import os\n"
			"import unittest\n\n"
			"atexit.register(os._exit, 3)\n\n"
			"class AtexitTest(unittest.TestCase):\n"
			"    def test_passes(self):\n"
			"        self.assertTrue(True)\n",
			encoding="utf-8",
		)

		result, _ = run_runner(tools_directory, tests_directory, "test_passes")
		# The runner exits before test modules' native shutdown callbacks run.
		assert result.returncode == 0, result.stdout + result.stderr
		assert "OK" in result.stdout + result.stderr, result.stdout + result.stderr


if __name__ == "__main__":
	check_unittest_with_timeout()
	print("unittest with timeout OK")
