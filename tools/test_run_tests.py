"""Check that run_tests.py streams, logs and ends its output with what failed."""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import run_tests
from run_tests import Phase, PhaseResult
from unittest_with_timeout import failure_summary_lines


TOOLS = Path(__file__).resolve().parent
# Prints the failures file it was handed, writes to stderr, and records one
# failure with a non-Latin traceback unless it is told to pass.
PHASE_CHILD = (
    "import json, os, sys\n"
    "print(os.environ['FMAN_TEST_FAILURES'])\n"
    "print('to stderr', file=sys.stderr)\n"
    "if sys.argv[1] != '0':\n"
    "    with open(os.environ['FMAN_TEST_FAILURES'], 'a', encoding='utf-8') as f:\n"
    "        f.write(json.dumps({'kind': 'FAIL', 'test': 'a.T.test_x',\n"
    "            'traceback': 'Traceback: boom \\u2603'}) + '\\n')\n"
    "sys.exit(int(sys.argv[1]))\n"
)
RECORD = {"kind": "FAIL", "test": "a.T.test_x", "traceback": "Traceback: boom"}


def child_phase(directory, exit_code):
    script = directory / "phase_child.py"
    script.write_text(PHASE_CHILD, encoding="utf-8")
    return Phase(
        "child", "Running child", [sys.executable, str(script), str(exit_code)]
    )


class ScanOutputTest(unittest.TestCase):
    def test_timeout_names_the_last_running_test(self):
        lines = [
            "Running test: a.T.test_one",
            "ok",
            "Running test: a.T.test_two",
            "Timeout (0:02:00)!",
        ] + ["stack {}".format(number) for number in range(12)]

        result = run_tests.scan_output("a", lines)

        self.assertEqual(result.hung_test, "a.T.test_two")
        self.assertEqual(result.tail, lines[-10:])

    def test_no_timeout_means_no_hung_test(self):
        result = run_tests.scan_output("a", ["Running test: a.T.test_one", "ok"])

        self.assertIsNone(result.hung_test)
        self.assertEqual(result.tail, ["Running test: a.T.test_one", "ok"])


class FormatSummaryTest(unittest.TestCase):
    LOG = Path("tmp") / "run_tests.log"

    def test_green_run_is_one_ok_line_and_the_log_path(self):
        results = [PhaseResult("test*.py"), PhaseResult("a.x_test")]

        summary = run_tests.format_summary(results, [], self.LOG)

        self.assertEqual(len(summary), 2, summary)
        self.assertTrue(summary[0].startswith("Result: OK"), summary)
        self.assertIn(str(self.LOG), summary[-1])

    def test_failed_phase_names_its_hung_test_and_passed_ones_are_counted(self):
        results = [
            PhaseResult("a.x_test", exit_code=1, hung_test="a.x_test.T.test_hang"),
            PhaseResult("a.y_test"),
        ]

        text = "\n".join(run_tests.format_summary(results, [], self.LOG))

        self.assertIn("1 of 2", text)
        self.assertIn("Failed test run: a.x_test (exit code 1)", text)
        self.assertIn("Hung test: a.x_test.T.test_hang", text)
        self.assertNotIn("a.y_test", text)

    def test_failed_phase_without_a_record_shows_its_tail(self):
        tail = ["line {}".format(number) for number in range(10)]
        results = [PhaseResult("a.x_test", exit_code=1, tail=tail)]

        text = "\n".join(run_tests.format_summary(results, [], self.LOG))

        for line in tail:
            self.assertIn(line, text)

    def test_records_come_before_the_log_path(self):
        results = [
            PhaseResult("test*.py", exit_code=1, failure_count=1, tail=["hidden"])
        ]

        summary = run_tests.format_summary(results, [RECORD], self.LOG)

        expected = failure_summary_lines([RECORD])
        self.assertEqual(summary[-1 - len(expected):-1], expected, summary)
        self.assertNotIn("hidden", "\n".join(summary))


class PhaseCommandsTest(unittest.TestCase):
    def test_isolated_modules_are_sorted_dotted_test_modules(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("a/x_test.py", "a/b/y_test.py", "a/test_z.py"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("", encoding="utf-8")

            self.assertEqual(
                run_tests.isolated_modules(root), ["a.b.y_test", "a.x_test"]
            )

    def test_phases_call_the_timeout_wrapper_verbosely(self):
        root = TOOLS.parent
        test_root = str(root / "src" / "unittest" / "python")
        wrapper = run_tests.timeout_wrapper()

        phases = run_tests.phase_commands(root)

        discover = phases[0]
        self.assertEqual(discover.name, "test*.py")
        self.assertEqual(discover.command[:len(wrapper)], wrapper)
        self.assertEqual(
            discover.command[len(wrapper):],
            ["discover", "-v", "-s", test_root, "-t", test_root, "-p", "test*.py"],
        )
        self.assertGreater(len(phases), 1)
        for phase in phases[1:]:
            with self.subTest(phase=phase.name):
                self.assertEqual(phase.command[:len(wrapper)], wrapper)
                self.assertEqual(phase.command[len(wrapper):], ["-v", phase.name])

    def test_wrapper_is_the_bat_on_windows_and_the_shell_script_elsewhere(self):
        with mock.patch.object(run_tests.os, "name", "nt"):
            self.assertEqual(
                run_tests.timeout_wrapper(),
                ["cmd", "/c", str(TOOLS / "unittest_with_timeout.bat")],
            )
        with mock.patch.object(run_tests.os, "name", "posix"):
            self.assertEqual(
                run_tests.timeout_wrapper(),
                [str(TOOLS / "unittest_with_timeout.sh")],
            )


class RunPhaseTest(unittest.TestCase):
    def test_stderr_reaches_console_and_log_and_records_are_counted(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            failures_file = directory / "failures.jsonl"
            env = dict(os.environ, FMAN_TEST_FAILURES=str(failures_file))
            console, log = io.StringIO(), io.StringIO()

            result = run_tests.run_phase(
                child_phase(directory, 1), console, log, env, failures_file
            )

            self.assertIn("to stderr", console.getvalue())
            self.assertIn("to stderr", log.getvalue())
            self.assertEqual(result.exit_code, 1)
            self.assertEqual(result.failure_count, 1)


class MainTest(unittest.TestCase):
    def run_main(self, root, exit_code):
        console = io.StringIO()
        code = run_tests.main([child_phase(root, exit_code)], root, console)
        return code, console.getvalue().splitlines()

    def test_failing_run_keeps_both_logs_and_ends_with_the_summary(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            code, lines = self.run_main(root, 1)

            self.assertEqual(code, 1)
            self.assertTrue((root / "tmp" / "run_tests.log").exists())
            last_failure = root / "tmp" / "run_tests.last_failure.log"
            self.assertIn("Failed test run: child", last_failure.read_text("utf-8"))
            self.assertTrue(lines[-1].startswith("Full log:"), lines)
            self.assertIn("==== 1 failing test(s) ====", lines)
            failures_file = Path(lines[1])
            self.assertEqual(failures_file.name[:19], "fman-test-failures-")
            self.assertFalse(failures_file.exists())

    def test_green_run_leaves_the_last_failure_untouched(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "tmp").mkdir()
            last_failure = root / "tmp" / "run_tests.last_failure.log"
            last_failure.write_text("old", encoding="utf-8")

            code, lines = self.run_main(root, 0)

            self.assertEqual(code, 0)
            self.assertEqual(last_failure.read_text("utf-8"), "old")
            self.assertTrue(lines[-2].startswith("Result: OK"), lines)
            self.assertFalse(Path(lines[1]).exists())

    def test_piped_stdout_survives_a_non_latin_traceback(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            code = (
                "import sys; from pathlib import Path; "
                f"sys.path.insert(0, {str(TOOLS)!r}); "
                "import run_tests, test_run_tests; "
                f"root = Path({str(root)!r}); "
                "sys.exit(run_tests.main([test_run_tests.child_phase(root, 1)], root))"
            )
            env = dict(os.environ)
            env.pop("PYTHONIOENCODING", None)
            env.pop("PYTHONUTF8", None)

            result = subprocess.run(
                [sys.executable, "-c", code],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=60,
                env=env,
            )

            output = result.stdout.decode("utf-8", errors="replace")
            self.assertEqual(result.returncode, 1, output + repr(result.stderr))
            self.assertIn("==== 1 failing test(s) ====", output)
            self.assertTrue(
                output.strip().splitlines()[-1].startswith("Full log:"), output
            )


if __name__ == "__main__":
    unittest.main()
