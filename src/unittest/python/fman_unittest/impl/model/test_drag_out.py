from fbs_runtime.platform import is_windows
from fman.impl.model.drag_out import DragOutMimeData
from fman.impl.util.qt import get_urls
from fman.url import as_url
from tempfile import mkdtemp
from unittest import TestCase
from unittest.mock import patch

import os
import shutil

ENTRY = 'zip://C:/a.zip/dir/README.txt'
# An absolute path on this OS: macOS would read C:/... as relative.
LOCAL_PATH = 'C:/local/notes.txt' if is_windows() else '/local/notes.txt'
LOCAL = as_url(LOCAL_PATH)

class DragOutMimeDataTest(TestCase):
	def setUp(self):
		self.tmp = mkdtemp()
		self.addCleanup(shutil.rmtree, self.tmp)
		patcher = patch('fman.impl.model.drag_out.mkdtemp', return_value=self.tmp)
		patcher.start()
		self.addCleanup(patcher.stop)
		patcher = patch('fman.impl.model.drag_out.copy')
		self.copy = patcher.start()
		self.addCleanup(patcher.stop)

	def test_drops_within_fman_get_the_archive_urls_without_extracting(self):
		data = DragOutMimeData([ENTRY, LOCAL])
		self.assertTrue(data.hasUrls())
		self.assertEqual([ENTRY, LOCAL], get_urls(data))
		self.copy.assert_not_called()

	def test_other_programs_get_archive_entries_as_files_on_disk(self):
		# Explorer only takes files on disk (CF_HDROP), which Qt builds from
		# text/uri-list. So asking for it extracts the entry, once.
		data = DragOutMimeData([ENTRY, LOCAL])
		extracted = as_url(os.path.join(self.tmp, 'README.txt'))
		paths = [url.toLocalFile() for url in data.urls()]
		data.urls()
		self.copy.assert_called_once_with(ENTRY, extracted)
		self.assertEqual(
			[os.path.join(self.tmp, 'README.txt'), LOCAL_PATH],
			[os.path.normpath(p) if 'README' in p else p for p in paths]
		)

	def test_entry_that_cannot_be_extracted_is_left_out(self):
		self.copy.side_effect = OSError('broken archive')
		data = DragOutMimeData([ENTRY, LOCAL])
		self.assertEqual([LOCAL_PATH], [u.toLocalFile() for u in data.urls()])
