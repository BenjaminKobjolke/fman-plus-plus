"""Tests for launching isolated copies of a frozen macOS fman.app."""

import hashlib
import os
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipIf
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import frozen_launch


def make_app(root: Path, version: str = '1.9.10') -> Path:
	"""Build a minimal fman.app with a framework symlink, as PyInstaller does."""
	app = root / 'build dir' / 'fman.app'
	macos = app / 'Contents' / 'MacOS'
	macos.mkdir(parents=True)
	(macos / 'fman').write_bytes(b'fman executable fixture')
	frameworks = app / 'Contents' / 'Frameworks'
	(frameworks / 'QtCore.framework' / 'Versions' / '5').mkdir(parents=True)
	(frameworks / 'QtCore.framework' / 'Versions' / '5' / 'QtCore').write_bytes(
		b'qt')
	(frameworks / 'QtCore').symlink_to(
		Path('QtCore.framework') / 'Versions' / '5' / 'QtCore')
	with (app / 'Contents' / 'Info.plist').open('wb') as stream:
		plistlib.dump({'CFBundleShortVersionString': version}, stream)
	return app


@skipIf(os.name == 'nt', 'Creating symlinks needs privileges on Windows')
class MacFrozenLaunchTest(TestCase):
	def setUp(self):
		patcher = patch.object(frozen_launch, 'frozen_platform', return_value='mac')
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_copies_app_with_its_internal_symlinks_and_reads_plist_version(self):
		with TemporaryDirectory() as temp:
			root = Path(temp).resolve()
			app = make_app(root)
			session_root = root / 'session'
			session_root.mkdir()
			executable = app / 'Contents' / 'MacOS' / 'fman'
			for given in (app, executable):
				with self.subTest(given=given.name):
					target = frozen_launch.prepare_frozen_launch(given, session_root)
					copied_app = session_root / 'app' / 'fman.app'
					self.assertEqual(executable, target.source_executable)
					self.assertEqual(
						copied_app / 'Contents' / 'MacOS' / 'fman', target.executable)
					self.assertEqual('1.9.10', target.version)
					self.assertEqual(
						hashlib.sha256(executable.read_bytes()).hexdigest(),
						target.sha256)
					link = copied_app / 'Contents' / 'Frameworks' / 'QtCore'
					self.assertTrue(link.is_symlink())
					self.assertEqual(b'qt', link.read_bytes())
					frozen_launch.shutil.rmtree(session_root / 'app')

	def test_rejects_symlinks_that_leave_the_app(self):
		with TemporaryDirectory() as temp:
			root = Path(temp).resolve()
			app = make_app(root)
			(root / 'outside.txt').write_text('outside', encoding='utf-8')
			(app / 'Contents' / 'Resources').mkdir()
			(app / 'Contents' / 'Resources' / 'escape').symlink_to(
				root / 'outside.txt')
			with self.assertRaisesRegex(ValueError, 'outside the app'):
				frozen_launch.prepare_frozen_launch(app, root / 'session')

	def test_rejects_paths_that_are_not_an_app_executable(self):
		with TemporaryDirectory() as temp:
			root = Path(temp).resolve()
			app = make_app(root)
			stray = root / 'fman'
			stray.write_bytes(b'not in a bundle')
			for path in (stray, app / 'Contents' / 'Info.plist', root / 'x.app'):
				with self.subTest(path=path.name):
					with self.assertRaisesRegex(ValueError, 'fman.app'):
						frozen_launch.prepare_frozen_launch(path, root / 'session')


class UnsupportedPlatformTest(TestCase):
	def test_names_both_supported_platforms(self):
		with patch.object(frozen_launch, 'frozen_platform', return_value=None):
			with self.assertRaisesRegex(ValueError, 'Windows and macOS only'):
				frozen_launch.prepare_frozen_launch('fman', 'session')


if __name__ == '__main__':
	from unittest import main
	main()
