"""
Drag data for files dragged out of a pane.

Other programs (Explorer, mail, editors) only accept files on disk: on Windows
Qt turns `text/uri-list` into CF_HDROP, which holds local paths only. A file
inside an archive (`zip://...`) is therefore extracted to a temp folder - but
only when a drop target first asks for `text/uri-list`. Drops within fman read
the fman URL format instead (fman/impl/util/qt `get_urls`), so they keep the
archive URLs and extract nothing.
"""
from fman.impl.util.qt import as_qurl, set_urls
from fman.url import as_url, basename, splitscheme
from PyQt5.QtCore import QMimeData
from tempfile import mkdtemp

import os.path

_URI_LIST = 'text/uri-list'

class DragOutMimeData(QMimeData):
	def __init__(self, urls):
		super().__init__()
		self._urls = urls
		self._local_qurls = None
		set_urls(self, urls)
	def retrieveData(self, mime_type, preferred_type):
		if mime_type != _URI_LIST:
			return super().retrieveData(mime_type, preferred_type)
		if self._local_qurls is None:
			self._local_qurls = [as_qurl(url) for url in _local_urls(self._urls)]
		return self._local_qurls

def copy(src_url, dst_url):
	# Imported late: fman.fs imports the fman package, which loads this model.
	from fman.fs import copy as fs_copy
	fs_copy(src_url, dst_url)

def _local_urls(urls):
	result = []
	for url in urls:
		if splitscheme(url)[0] == 'file://':
			result.append(url)
			continue
		# shortcut: copies stay in the temp folder (the OS cleans it), and the
		# extraction blocks the drag until it is done; fine for typical files.
		dst = as_url(os.path.join(mkdtemp(prefix='fman-drag-'), basename(url)))
		try:
			copy(url, dst)
		# OSError includes io.UnsupportedOperation. A file that cannot be
		# extracted is left out rather than failing the whole drop.
		except (OSError, NotImplementedError):
			continue
		result.append(dst)
	return result
