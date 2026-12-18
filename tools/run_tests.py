"""Run the whole fman_unittest suite and end its output with what failed.

The Tickets Watcher's nightly check keeps only the tail of run_tests.bat's
output, so a failure further up was lost. This streams every line as before,
saves the complete output to tmp/run_tests.log, keeps the last failing run in
tmp/run_tests.last_failure.log and ends with a summary of the failed phases.

Tests named *_test.py each get their own process because their QApplication
state must not leak between modules. Does not run fman_integrationtest.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from unittest_with_timeout import (
	FAILURES_FILE_ENV,
	failure_summary_lines,
	read_failure_records,
)


TOOLS = Path(__file__).resolve().parent
LOG_NAME = "run_tests.log"
LAST_FAILURE_LOG_NAME = "run_tests.last_failure.log"
TAIL_LINES = 10
DISCOVER_PHASE = "test*.py"
RUNNING_TEST_LINE = re.compile(r"^Running test: (.+)")
# faulthandler's line when unittest_with_timeout.py kills a hung test.
TIMEOUT_LINE = re.compile(r"^Timeout \(")


@dataclass
class Phase:
	name: str
	header: str
	command: list[str]


@dataclass
class PhaseResult:
	name: str
	exit_code: int = 0
	failure_count: int = 0
	hung_test: str | None = None
	tail: list[str] = field(default_factory=list)

	@property
	def failed(self) -> bool:
		return self.exit_code != 0


def test_root_of(root: Path) -> Path:
	return root / "src" / "unittest" / "python"


def isolated_modules(test_root: Path) -> list[str]:
	return sorted(
		".".join(path.relative_to(test_root).with_suffix("").parts)
		for path in test_root.rglob("*_test.py")
	)


def timeout_wrapper() -> list[str]:
	"""The command that runs unittest_with_timeout.py on the project venv."""
	if os.name == "nt":
		# shortcut: cmd /c strips quotes from a path with spaces; quote the
		# line with cmd /s /c if the checkout ever moves to such a path.
		return ["cmd", "/c", str(TOOLS / "unittest_with_timeout.bat")]
	return [str(TOOLS / "unittest_with_timeout.sh")]


def phase_commands(root: Path) -> list[Phase]:
	wrapper = timeout_wrapper()
	test_root = str(test_root_of(root))
	phases = [
		Phase(
			DISCOVER_PHASE,
			"Running unit test suite: " + DISCOVER_PHASE,
			wrapper + [
				"discover", "-v", "-s", test_root, "-t", test_root,
				"-p", DISCOVER_PHASE,
			],
		)
	]
	for module in isolated_modules(test_root_of(root)):
		phases.append(
			Phase(module, "Running test module: " + module, wrapper + ["-v", module])
		)
	return phases


def scan_output(name: str, lines) -> PhaseResult:
	"""Read a phase's output lines, noting the hung test and the last lines."""
	running = None
	hung_test = None
	tail = deque(maxlen=TAIL_LINES)
	for line in lines:
		match = RUNNING_TEST_LINE.match(line)
		if match:
			running = match.group(1)
		elif TIMEOUT_LINE.match(line):
			hung_test = running
		tail.append(line)
	return PhaseResult(name, hung_test=hung_test, tail=list(tail))


def emit(line: str, console, log) -> None:
	# Flushed per line so a hanging test's progress still shows live.
	for stream in (console, log):
		stream.write(line + "\n")
		stream.flush()


def run_phase(phase: Phase, console, log, env, failures_file: Path) -> PhaseResult:
	emit(phase.header, console, log)
	records_before = len(read_failure_records(failures_file))
	with subprocess.Popen(
		phase.command,
		stdin=subprocess.DEVNULL,
		stdout=subprocess.PIPE,
		stderr=subprocess.STDOUT,
		env=env,
	) as process:

		def streamed_lines():
			for raw in process.stdout:
				line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
				emit(line, console, log)
				yield line

		result = scan_output(phase.name, streamed_lines())
	result.exit_code = process.returncode
	result.failure_count = len(read_failure_records(failures_file)) - records_before
	return result


def format_summary(results: list[PhaseResult], records, log_path: Path) -> list[str]:
	log_line = "Full log: {}".format(log_path)
	failed = [result for result in results if result.failed]
	if not failed:
		return ["Result: OK ({} test runs passed)".format(len(results)), log_line]
	lines = [
		"==== run_tests summary ====",
		"Result: FAILED ({} of {} test runs failed)".format(len(failed), len(results)),
	]
	for result in failed:
		lines.append(
			"Failed test run: {} (exit code {})".format(result.name, result.exit_code)
		)
		if result.hung_test:
			lines.append("  Hung test: {}".format(result.hung_test))
		if not result.failure_count:
			lines.append("  Last {} output lines:".format(len(result.tail)))
			lines.extend("    " + line for line in result.tail)
	return lines + failure_summary_lines(records) + [log_line]


def child_env(root: Path, failures_file: Path) -> dict:
	env = dict(os.environ)
	env["PYTHONPATH"] = os.pathsep.join(
		str(path) for path in (
			root / "src" / "main" / "python",
			test_root_of(root),
			root / "src" / "main" / "resources" / "base" / "Plugins" / "Core",
		)
	)
	env["PYTHONIOENCODING"] = "utf-8"
	# Keeps stdout and stderr lines in order and live in the merged pipe.
	env["PYTHONUNBUFFERED"] = "1"
	env[FAILURES_FILE_ENV] = str(failures_file)
	return env


def main(phases=None, root: Path = TOOLS.parent, console=None) -> int:
	if console is None:
		# A piped stdout on Windows is cp1252 with errors="strict"; a non-Latin
		# test name or traceback must not end the run.
		sys.stdout.reconfigure(errors="replace")
		console = sys.stdout
	if phases is None:
		phases = phase_commands(root)
	log_directory = root / "tmp"
	log_directory.mkdir(exist_ok=True)
	log_path = log_directory / LOG_NAME
	# Unique because %TEMP% is shared by parallel runs.
	handle, failures_name = tempfile.mkstemp(
		prefix="fman-test-failures-", suffix=".jsonl"
	)
	os.close(handle)
	failures_file = Path(failures_name)
	try:
		env = child_env(root, failures_file)
		with open(log_path, "w", encoding="utf-8", newline="\n") as log:
			results = [
				run_phase(phase, console, log, env, failures_file) for phase in phases
			]
			records = read_failure_records(failures_file)
			for line in format_summary(results, records, log_path):
				emit(line, console, log)
	finally:
		failures_file.unlink(missing_ok=True)
	if any(result.failed for result in results):
		shutil.copyfile(log_path, log_directory / LAST_FAILURE_LOG_NAME)
		return 1
	return 0


if __name__ == "__main__":
	sys.exit(main())
