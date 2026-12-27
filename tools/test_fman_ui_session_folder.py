"""Verify bounded Windows deletion retries and the session boundary."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import session_folder


@contextmanager
def hold_without_delete_sharing(path: Path) -> Iterator[None]:
	import win32con
	import win32file

	handle = win32file.CreateFile(str(path), win32con.GENERIC_READ,
		win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE, None,
		win32con.OPEN_EXISTING, win32con.FILE_ATTRIBUTE_NORMAL, None)
	try:
		yield
	finally:
		handle.Close()


class SessionFolderTest(TestCase):
	def setUp(self) -> None:
		base = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.root = base / 'session'
		self.root.mkdir()
		self.outside = base / 'keep'
		self.outside.touch()
		self.file = self.root / 'locked'
		self.file.touch()

	@skipUnless(os.name == 'nt', 'Windows delete sharing')
	def test_retries_a_brief_sharing_denial(self) -> None:
		with ExitStack() as lock, patch.object(session_folder, 'sleep',
				create=True, side_effect=lambda _delay: lock.close()) as sleep:
			lock.enter_context(hold_without_delete_sharing(self.file))
			session_folder.remove_session_folder(self.root)
		sleep.assert_called_once()
		self.assertFalse(self.root.exists())
		self.assertTrue(self.outside.is_file())

	def test_error_callback_never_deletes_outside_session(self) -> None:
		def remove(_root, *, onexc):
			onexc(os.unlink, str(self.outside), PermissionError(13, 'denied'))

		with patch.object(session_folder.shutil, 'rmtree', side_effect=remove):
			with self.assertRaises(PermissionError):
				session_folder.remove_session_folder(self.root)
		self.assertTrue(self.outside.is_file())

	def test_error_callback_tolerates_confirmed_child_disappearance(self) -> None:
		def remove(_root, *, onexc):
			self.file.unlink()
			onexc(os.unlink, str(self.file), PermissionError(13, 'denied'))
			self.root.rmdir()

		with patch.object(session_folder.shutil, 'rmtree', side_effect=remove):
			session_folder.remove_session_folder(self.root)
		self.assertFalse(self.root.exists())
