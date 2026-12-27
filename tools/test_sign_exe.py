"""Exercise the Windows signing wrapper with dummy executables and a fake uv."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WRAPPER = Path(__file__).with_name("sign_exe.bat")
EXE_BYTES = b"unsigned test executable"
MODULE_PATH = "inherited-test-module-path"
PROGRESS = "Fake signer progress"

FAKE_UV = rf"""@echo off
echo %*>"%SIGN_TEST_CALL%"
cd>>"%SIGN_TEST_CALL%"
if defined PSModulePath echo PSModulePath was inherited>>"%SIGN_TEST_CALL%"
echo {PROGRESS}
"%SystemRoot%\System32\findstr.exe" /x /c:"{PROGRESS}" "%SIGN_TEST_STDOUT%" >nul
if errorlevel 1 exit /b 99
if not "%SIGN_TEST_EXIT%"=="0" echo Fake signer error 1>&2
exit /b %SIGN_TEST_EXIT%
"""

CALL_WRAPPER = r"""@echo off
call "%~dp0sign_exe.bat" %*
set "SIGN_RESULT=%ERRORLEVEL%"
cd>"%SIGN_TEST_RETURN%"
set PSModulePath>>"%SIGN_TEST_RETURN%"
exit /b %SIGN_RESULT%
"""


@unittest.skipUnless(os.name == "nt", "requires Windows cmd.exe")
class SignExeTest(unittest.TestCase):
    """Run the actual batch control flow in an isolated checkout."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="fman signing ")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.release_tool = root / "fake signer checkout"
        self.caller = root / "caller's release"
        self.sibling_release_tool = root / "release-tool"
        scripts = root / "fman checkout" / "tools"
        fake_bin = root / "bin"
        for directory in (scripts, fake_bin, self.release_tool, self.caller):
            directory.mkdir(parents=True)

        shutil.copy(WRAPPER, scripts)
        self.launcher = scripts / "invoke.cmd"
        self.launcher.write_text(CALL_WRAPPER, encoding="utf-8")
        (fake_bin / "uv.cmd").write_text(FAKE_UV, encoding="utf-8")
        self.uv_call = root / "uv-call.txt"
        self.return_state = root / "return-state.txt"
        self.stdout = root / "stdout.txt"
        self.env = {
            **os.environ,
            "PATH": str(fake_bin),
            "PATHEXT": ".CMD",
            "PSMODULEPATH": MODULE_PATH,
            "RELEASE_TOOL_DIR": str(self.release_tool),
            "SIGN_TEST_CALL": str(self.uv_call),
            "SIGN_TEST_RETURN": str(self.return_state),
            "SIGN_TEST_STDOUT": str(self.stdout),
        }

    def _run_wrapper(
        self, *args: str, child_exit: int = 0
    ) -> subprocess.CompletedProcess[str]:
        cmd = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
        env = {**self.env, "SIGN_TEST_EXIT": str(child_exit)}
        self.uv_call.unlink(missing_ok=True)
        self.return_state.unlink(missing_ok=True)
        # The fake inspects this output before exiting, so replaying it fails.
        with self.stdout.open("wb") as stdout:
            result = subprocess.run(
                [str(cmd), "/d", "/c", "call", str(self.launcher), *args],
                cwd=self.caller,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=subprocess.PIPE,
                encoding="oem",
                timeout=5,
            )
        result.stdout = self.stdout.read_text(encoding="oem")
        return result

    def _make_exe(self, relative_path: str) -> Path:
        executable = self.caller / relative_path
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.write_bytes(EXE_BYTES)
        return executable

    def _assert_signer_call(self, executable: Path) -> None:
        self.assertTrue(self.uv_call.is_file(), "The fake uv was never called")
        self.assertEqual(
            self.uv_call.read_text(encoding="oem").splitlines(),
            [
                f'run python -m release_tool sign "{executable}" "xida remote"',
                str(self.release_tool),
            ],
        )
        self.assertEqual(executable.read_bytes(), EXE_BYTES)

    def _assert_caller_state_restored(self) -> None:
        cwd, module_path = self.return_state.read_text(encoding="oem").splitlines()
        self.assertEqual(Path(cwd), self.caller)
        self.assertEqual(
            module_path.casefold(), f"PSModulePath={MODULE_PATH}".casefold()
        )

    def _assert_rejected(self, message: str, *args: str) -> None:
        result = self._run_wrapper(*args)
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn(message, output)
        self.assertNotIn("Signed:", output)
        self.assertFalse(self.uv_call.exists())
        self._assert_caller_state_restored()

    def test_rejects_missing_argument(self) -> None:
        self._assert_rejected("no exe path given")

    def test_rejects_missing_executable(self) -> None:
        self._assert_rejected("exe not found", "missing fman.exe")

    def test_rejects_directory_in_place_of_executable(self) -> None:
        (self.caller / "not a file.exe").mkdir()
        self._assert_rejected("exe not found", "not a file.exe")

    def test_rejects_unavailable_release_tool(self) -> None:
        executable = self._make_exe("fman.exe")
        self.release_tool.rmdir()
        self._assert_rejected("release-tool checkout", str(executable))
        self.assertEqual(executable.read_bytes(), EXE_BYTES)

    def test_defaults_to_release_tool_next_to_the_checkout(self) -> None:
        executable = self._make_exe("fman.exe")
        del self.env["RELEASE_TOOL_DIR"]
        self.release_tool = self.sibling_release_tool
        self.release_tool.mkdir()
        result = self._run_wrapper(str(executable))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self._assert_signer_call(executable)
        self._assert_caller_state_restored()

    def test_signs_both_executables_with_the_remote_profile(self) -> None:
        app = self._make_exe(r"release candidate\fman's app\fman.exe")
        installer = self._make_exe(r"release candidate\fmanSetup.exe")
        for executable, argument in (
            (app, str(app.relative_to(self.caller))),
            (installer, str(installer)),
        ):
            with self.subTest(executable=executable):
                result = self._run_wrapper(argument)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self._assert_signer_call(executable)
                self._assert_caller_state_restored()
                self.assertIn(PROGRESS, result.stdout)
                self.assertIn("Signed:", result.stdout)

    def test_preserves_signer_failures(self) -> None:
        executable = self._make_exe("fman.exe")
        # Release-tool uses exit code 2 for configuration failures.
        for child_exit in (2, 7, -1):
            with self.subTest(child_exit=child_exit):
                result = self._run_wrapper(str(executable), child_exit=child_exit)
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, child_exit % (2**32), output)
                self._assert_signer_call(executable)
                self._assert_caller_state_restored()
                self.assertIn(PROGRESS, result.stdout)
                self.assertIn("Fake signer error", result.stderr)
                self.assertIn("signing failed", output)
                self.assertNotIn("Signed:", output)


if __name__ == "__main__":
    unittest.main()
