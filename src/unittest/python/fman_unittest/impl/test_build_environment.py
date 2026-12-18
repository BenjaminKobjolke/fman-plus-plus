"""Tests for the fbs PyInstaller interpreter adapter."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / 'build' / 'python'))

import fbs.freeze
from fbs import SETTINGS
from fbs_runtime import FbsError

from build_impl.pyinstaller_environment import install

SELECTED_PYTHON = 'build_impl.pyinstaller_environment.sys.executable'


class PyInstallerEnvironmentTest(unittest.TestCase):
	def test_only_pyinstaller_uses_current_interpreter_and_install_is_idempotent(self):
		original = Mock(return_value='result')
		module = SimpleNamespace(run=original)
		install(module)
		patched = module.run
		install(module)
		self.assertIs(module.run, patched)
		with patch(SELECTED_PYTHON, 'selected-python'):
			self.assertEqual('result', module.run(
				['pyinstaller', '--name', 'fman'], capture_output=True, text=True))
		self.assertEqual(['selected-python', '-m', 'PyInstaller', '--name', 'fman'],
			original.call_args.args[0])
		self.assertTrue(original.call_args.kwargs['capture_output'])
		module.run(['other-command'])
		self.assertEqual(['other-command'], original.call_args.args[0])


class FbsRunPyInstallerIntegrationTest(unittest.TestCase):
	"""Drive installed fbs' real run_pyinstaller with only process execution mocked."""

	def _run_pyinstaller(self, completed):
		# rename: on macOS fbs moves PyInstaller's target/fman.app to the
		# freeze dir, which this mocked run never created.
		process = Mock(return_value=completed)
		with tempfile.TemporaryDirectory() as project_dir, \
				patch.dict(SETTINGS, {
					'project_dir': project_dir, 'app_name': 'fman',
					'hidden_imports': ['pyte'], 'extra_pyinstaller_args': [],
					'main_module': 'src/main/python/main.py',
					'freeze_dir': 'target/fman'}), \
				patch.object(fbs.freeze, 'run', process), \
				patch.object(fbs.freeze, 'rename'), \
				patch.object(
					fbs.freeze, '_fman_python_patched', False, create=True), \
				patch.object(
					fbs.freeze, '_generate_runtime_hook', return_value='hook.py'), \
				patch(SELECTED_PYTHON, 'selected-python'):
			install(fbs.freeze)
			try:
				fbs.freeze.run_pyinstaller(['--windowed'])
			finally:
				self.args, self.kwargs = process.call_args

	def test_runs_pyinstaller_module_with_fbs_arguments(self):
		self._run_pyinstaller(subprocess.CompletedProcess([], 0, '', ''))
		command = self.args[0]
		self.assertEqual(['selected-python', '-m', 'PyInstaller', '--name', 'fman'],
			command[:5])
		for option in ('--hidden-import', 'pyte', '--windowed', '--runtime-hook',
				'hook.py', '--noconfirm'):
			self.assertIn(option, command)
		self.assertEqual({'capture_output': True, 'text': True}, self.kwargs)

	def test_failed_pyinstaller_still_raises_fbs_error(self):
		with self.assertRaisesRegex(FbsError, 'boom'):
			self._run_pyinstaller(subprocess.CompletedProcess([], 1, '', 'boom'))


if __name__ == '__main__':
	unittest.main()
