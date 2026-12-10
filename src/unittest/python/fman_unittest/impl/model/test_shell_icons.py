from fman import PLATFORM
from fman.impl.model.shell_icons import ShellIconProvider
from pathlib import Path
from PyQt5.QtCore import QFileInfo, QSize
from PyQt5.QtWidgets import QApplication
from shutil import copyfile
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase, skipIf
from unittest.mock import patch
import sys

_APP = QApplication.instance() or QApplication([])

@skipIf(PLATFORM != 'Windows', 'Windows shell icons are platform-specific')
class ShellIconProviderTest(TestCase):

	def test_regular_files_share_an_icon_per_extension(self):
		with TemporaryDirectory() as directory:
			first = Path(directory, 'first.txt')
			second = Path(directory, 'second.txt')
			first.touch()
			second.touch()
			provider = ShellIconProvider()

			self.assertIs(
				provider.icon(QFileInfo(str(first))),
				provider.icon(QFileInfo(str(second)))
			)

	def test_regular_files_get_individual_icons_when_overlays_are_enabled(self):
		with TemporaryDirectory() as directory:
			first = Path(directory, 'first.txt')
			second = Path(directory, 'second.txt')
			first.touch()
			second.touch()
			provider = ShellIconProvider()
			provider.set_overlay_icons_enabled(True)

			self.assertIsNot(
				provider.icon(QFileInfo(str(first))),
				provider.icon(QFileInfo(str(second)))
			)

	def test_executables_and_directories_keep_file_specific_icons(self):
		with TemporaryDirectory() as directory:
			first_exe = Path(directory, 'first.exe')
			second_exe = Path(directory, 'second.exe')
			copyfile(sys.executable, first_exe)
			copyfile(sys.executable, second_exe)
			first_dir = Path(directory, 'first')
			second_dir = Path(directory, 'second')
			first_dir.mkdir()
			second_dir.mkdir()
			provider = ShellIconProvider()

			self.assertIsNot(
				provider.icon(QFileInfo(str(first_exe))),
				provider.icon(QFileInfo(str(second_exe)))
			)
			self.assertIsNot(
				provider.icon(QFileInfo(str(first_dir))),
				provider.icon(QFileInfo(str(second_dir)))
			)

	def test_icon_has_materialized_standard_sizes(self):
		with TemporaryDirectory() as directory:
			file_path = Path(directory, 'file.txt')
			file_path.touch()
			icon = ShellIconProvider().icon(QFileInfo(str(file_path)))

		self.assertTrue(all(
			QSize(size, size) in icon.availableSizes()
			for size in (16, 32, 48)
		))

	def test_icon_can_be_fetched_and_rasterized_in_a_worker_thread(self):
		with TemporaryDirectory() as directory:
			file_path = Path(directory, 'file.txt')
			file_path.touch()
			provider = ShellIconProvider()
			result = []
			worker = Thread(target=lambda: result.append(
				provider.icon(QFileInfo(str(file_path))).pixmap(QSize(16, 16))
			))
			worker.start()
			worker.join()

		self.assertEqual(1, len(result))
		self.assertFalse(result[0].isNull())

	def test_shortcut_icon_does_not_query_the_shortcut_target(self):
		with TemporaryDirectory() as directory:
			shortcut = Path(directory, 'remote.lnk')
			shortcut.write_bytes(b'')
			provider = ShellIconProvider()
			with patch.object(provider, '_provider') as qt_provider:
				icon = provider.icon(_TargetFollowingFileInfo(str(shortcut)))

		qt_provider.icon.assert_not_called()
		self.assertFalse(icon.isNull())

	def test_local_shortcut_keeps_the_shell_icon(self):
		with TemporaryDirectory() as directory:
			shortcut = str(Path(directory, 'local.lnk'))
			_create_shortcut(shortcut, directory)
			icon = ShellIconProvider().icon(QFileInfo(shortcut))

			# The shell's small icon is DPI-dependent: 16 px at 100 %.
			small = min(icon.availableSizes(), key=QSize.width)
			self.assertEqual(
				_shell_small_icon(shortcut), icon.pixmap(small).toImage()
			)
		largest = max(icon.availableSizes(), key=QSize.width)
		self.assertGreaterEqual(largest.width(), 48)

class _TargetFollowingFileInfo(QFileInfo):
	"""
	Qt resolves a .lnk to its target for these calls - about 21 s per shortcut
	to an unreachable network share (upstream #729).
	"""
	def isDir(self):
		raise AssertionError('followed the shortcut to its target')
	isFile = isSymLink = exists = isDir

def _shell_small_icon(path):
	"""
	The reference is the shell, not QFileIconProvider: on the offscreen
	platform the test runners use, Qt falls back to its style's link icon.
	"""
	from fman.impl.model.shell_overlays import SHGFI_ADDOVERLAYS, \
		SHGFI_ICON, SHGFI_OVERLAYINDEX, SHGFI_SMALLICON, SHGFI_SYSICONINDEX
	from PyQt5.QtWinExtras import QtWin
	from win32com.shell import shell
	import win32gui
	_, (h_icon, *_) = shell.SHGetFileInfo(
		path, 0, SHGFI_ICON | SHGFI_SMALLICON | SHGFI_SYSICONINDEX |
		SHGFI_ADDOVERLAYS | SHGFI_OVERLAYINDEX
	)
	try:
		return QtWin.fromHICON(h_icon).toImage()
	finally:
		win32gui.DestroyIcon(h_icon)

def _create_shortcut(path, target):
	from win32com.client import Dispatch
	shortcut = Dispatch('WScript.Shell').CreateShortcut(path)
	shortcut.TargetPath = target
	shortcut.Save()

