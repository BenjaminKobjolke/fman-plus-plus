"""The helper of a packaged fman, if there is one with the current code.

Uses the executable that FMAN_FROZEN_EXE names, or else target/fman/fman.exe.
"""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu import HELPER_ARG
from fman_unittest.impl.system_context_menu.helper_process_case import \
	TIMEOUT_SECONDS
from fman_unittest.impl.system_context_menu.real_action_case import \
	FROZEN_EXE_VARIABLE
from pathlib import Path
from subprocess import DEVNULL, run
from tempfile import TemporaryDirectory
from unittest import SkipTest, TestCase, skipUnless
from unittest.mock import patch

import fman
import marshal
import os

if is_windows():
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		run_real_actions

SUPPLIED_EXE_VARIABLE = 'FMAN_FROZEN_EXE'
_SOURCES = Path(fman.__file__).parent
_DEFAULT_EXE = _SOURCES.parents[3] / 'target' / 'fman' / 'fman.exe'
_UNVERIFIED = ' The packaged Windows context menu was not tested. Build ' \
	'fman with tools\\build_windows.bat first.'


def get_outdated_modules(exe):
	"""Modules of the helper that the executable lacks or has differently."""
	from PyInstaller.archive.readers import CArchiveReader
	archive = CArchiveReader(str(exe))
	modules = archive.open_embedded_archive('PYZ.pyz')
	result = []
	for path in (_SOURCES / 'impl' / 'system_context_menu').glob('*.py'):
		package = 'fman.impl.system_context_menu'
		name = package if path.stem == '__init__' \
			else package + '.' + path.stem
		if name not in modules.toc or modules.extract(name) != _compile(path):
			result.append(name)
	# An old one would ignore the argument and start fman.
	main = _SOURCES / 'main.py'
	if marshal.loads(archive.extract('main')) != _compile(main):
		result.append('main')
	return result


def _compile(path):
	# Code objects are equal when only their file names differ.
	return compile(path.read_bytes(), str(path), 'exec', dont_inherit=True)


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class FrozenHelperTest(TestCase):
	@classmethod
	def setUpClass(cls):
		supplied = os.environ.get(SUPPLIED_EXE_VARIABLE)
		cls.exe = Path(supplied or _DEFAULT_EXE)
		if not cls.exe.is_file():
			problem = '%s does not exist.' % cls.exe
		else:
			outdated = get_outdated_modules(cls.exe)
			if not outdated:
				return
			problem = '%s does not contain the current code of: %s.' % (
				cls.exe, ', '.join(sorted(outdated))
			)
		if supplied:
			raise AssertionError(problem)
		raise SkipTest(problem + _UNVERIFIED)

	def setUp(self):
		self.directory = Path(self.enterContext(TemporaryDirectory()))
		self.profile = self.directory / 'profile'
		self.enterContext(patch.dict(os.environ, {
			'FMAN_DATA_DIRECTORY': str(self.profile),
			FROZEN_EXE_VARIABLE: str(self.exe)
		}))

	def test_real_menu_dialog_and_exit(self):
		run_real_actions(self, self.directory / 'output')
		self.assertFalse(self.profile.exists())

	def test_only_exits_without_a_session(self):
		process = run(
			[self.exe, HELPER_ARG, 'channel'], stdin=DEVNULL, stdout=DEVNULL,
			stderr=DEVNULL, timeout=TIMEOUT_SECONDS
		)
		self.assertEqual(1, process.returncode)
		self.assertFalse(self.profile.exists())
