from core.archive_copies import _WriteBack, origin_of, remember_origin, \
	write_back_now
from core.commands.util import local_copy
from fman.url import as_url
from io import UnsupportedOperation
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from unittest import TestCase
from unittest.mock import patch

import os
import shutil

class LocalCopyTest(TestCase):
	def setUp(self):
		# Like most file systems, resolve to the same URL.
		self.resolve = self.enterContext(patch(
			'core.commands.util.resolve', side_effect=lambda url: url
		))

	def test_url_of_a_real_file_is_not_copied(self):
		# The flat:// file system of the fman-flatview plugin lists real files.
		self.resolve.side_effect = ['file://C:/dir/sub/a.mp4']
		with patch('core.commands.util.copy') as copy:
			self.assertEqual(
				'file://C:/dir/sub/a.mp4', local_copy('flat://C:/dir/sub|a.mp4')
			)
		copy.assert_not_called()

	def test_failed_resolve_leaves_the_error_to_the_copy(self):
		self.resolve.side_effect = FileNotFoundError('gone')
		with patch('core.commands.util.copy', side_effect=OSError('boom')), \
				patch('core.commands.util.mkdtemp', return_value='C:/t'), \
				patch('core.commands.util.show_alert') as alert:
			self.assertIsNone(local_copy('zip:///C:/a.zip/a.txt'))
		self.assertIn('boom', alert.call_args.args[0])

	def test_local_file_is_returned_unchanged(self):
		with patch('core.commands.util.copy') as copy:
			self.assertEqual('file:///C:/a.txt', local_copy('file:///C:/a.txt'))
		copy.assert_not_called()

	def test_archive_entry_is_copied_into_a_temp_dir(self):
		tmp = mkdtemp()
		self.addCleanup(shutil.rmtree, tmp)
		with patch('core.commands.util.mkdtemp', return_value=tmp), \
				patch('core.commands.util.copy') as copy:
			local = local_copy('zip:///C:/a.zip/dir/README.txt')
		self.assertEqual(as_url(os.path.join(tmp, 'README.txt')), local)
		copy.assert_called_once_with('zip:///C:/a.zip/dir/README.txt', local)
		# So a save of the copy can be written back into the archive.
		self.assertEqual('zip:///C:/a.zip/dir/README.txt', origin_of(local))

	def test_file_system_without_copy_keeps_the_not_supported_alert(self):
		for error in (UnsupportedOperation(), NotImplementedError()):
			with self.subTest(error=type(error).__name__), \
					patch('core.commands.util.copy', side_effect=error), \
					patch('core.commands.util.mkdtemp', return_value='C:/t'), \
					patch('core.commands.util.show_alert') as alert:
				self.assertIsNone(local_copy('ftp://host/a.txt', 'Viewing'))
			self.assertIn('Viewing files from ftp://', alert.call_args.args[0])

	def test_read_error_alerts(self):
		with patch('core.commands.util.copy', side_effect=OSError('boom')), \
				patch('core.commands.util.mkdtemp', return_value='C:/t'), \
				patch('core.commands.util.show_alert') as alert:
			self.assertIsNone(local_copy('zip:///C:/a.zip/a.txt'))
		self.assertIn('boom', alert.call_args.args[0])

class WriteBackTest(TestCase):
	ORIGIN = 'zip://C:/a.zip/README.txt'

	def setUp(self):
		folder = TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.path = Path(folder.name) / 'README.txt'
		self.path.write_text('old', encoding='utf-8')
		self.url = as_url(str(self.path))
		remember_origin(self.url, self.ORIGIN)
		self.copy = self._patch('copy')
		self.notify = self._patch('notify_file_changed')
		self.status = self._patch('show_status_message')
		self.write_back = _WriteBack(self.url, self.ORIGIN)

	def test_unchanged_copy_is_not_written_back(self):
		self.assertTrue(self.write_back.check())
		self.copy.assert_not_called()

	def test_save_is_written_back_once_it_has_settled(self):
		self._save(1)
		self.write_back.check()  # the editor may still be writing
		self.copy.assert_not_called()
		self.write_back.check()
		self.copy.assert_called_once_with(self.url, self.ORIGIN)
		self.notify.assert_called_once_with(self.ORIGIN)
		self.write_back.check()
		self.copy.assert_called_once()  # not again without a new save

	def test_failed_write_back_shows_why(self):
		self.copy.side_effect = OSError('locked')
		self._save(1)
		self.write_back.check()
		self.write_back.check()
		self.assertIn('locked', self.status.call_args.args[0])
		self.notify.assert_not_called()

	def test_write_back_now_copies_in_the_background(self):
		# The zip file system's file-added notice must not run on the GUI
		# thread (the pane model asserts that), so the copy is threaded.
		with patch('core.archive_copies.Thread') as thread:
			write_back_now(self.url)
		self.assertEqual(
			(self.url, self.ORIGIN), thread.call_args.kwargs['args']
		)
		thread.return_value.start.assert_called_once_with()

	def test_write_back_now_ignores_files_not_from_an_archive(self):
		with patch('core.archive_copies.Thread') as thread:
			write_back_now(as_url(r'C:\not\a\copy.txt'))
		thread.assert_not_called()

	def test_stops_when_the_copy_is_gone(self):
		self.path.unlink()
		self.assertFalse(self.write_back.check())

	def _save(self, seconds_later):
		mtime = os.path.getmtime(self.path) + seconds_later
		os.utime(self.path, (mtime, mtime))

	def _patch(self, name):
		patcher = patch('core.archive_copies.' + name)
		self.addCleanup(patcher.stop)
		return patcher.start()
