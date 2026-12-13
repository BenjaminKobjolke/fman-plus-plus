"""
Where each local temp copy of an archive entry came from, so edits can go back.

Opening, viewing or editing a file inside an archive works on a copy in the
temp folder (`local_copy` in core/commands/util.py), which registers it here.
The text viewer's Save asks `origin_of` (core/textviewer_save.py); the external
editor's saves are picked up by `write_back_on_change` (core/commands/editor.py).
"""
from fman import show_status_message
from fman.fs import copy, notify_file_changed
from fman.url import as_human_readable
from threading import Lock, Thread

import os.path
import time

# How often the external editor's copy is checked for a save.
_POLL_SECONDS = 1

_origins = {}
_copy_lock = Lock()

def _key(local_url):
	return os.path.normcase(os.path.normpath(as_human_readable(local_url)))

def remember_origin(local_url, origin_url):
	_origins[_key(local_url)] = origin_url

def origin_of(local_url):
	return _origins.get(_key(local_url))

class _WriteBack:
	"""
	Copies `local_url` back to the archive it came from after each save.
	An editor may write a file in several steps, so a change is copied only
	once the modification time has stayed the same for one check.
	"""
	def __init__(self, local_url, origin):
		self._local_url = local_url
		self._path = as_human_readable(local_url)
		self._origin = origin
		self._copied = self._seen = os.path.getmtime(self._path)
	def check(self):
		"""Returns whether to keep watching: False once the copy is gone."""
		try:
			mtime = os.path.getmtime(self._path)
		except OSError:
			return False
		if mtime != self._seen:
			self._seen = mtime
		elif mtime != self._copied:
			self._copied = mtime
			_copy_back(self._local_url, self._origin)
		return True

def _copy_back(local_url, origin):
	# Off the GUI thread only: the zip file system's file-added notice reaches
	# the pane model, which refuses to run on the main thread. The lock keeps
	# two quick saves from running 7-Zip on the same archive at once.
	with _copy_lock:
		try:
			copy(local_url, origin)
		except OSError as e:
			show_status_message(
				'Could not save %s: %s' % (
					as_human_readable(origin), e.strerror or e
				)
			)
			return
	notify_file_changed(origin)

def write_back_now(local_url):
	"""
	If `local_url` is a registered copy, copies it back into its archive in
	the background. Failures are reported in the status bar.
	"""
	origin = origin_of(local_url)
	if origin is not None:
		Thread(
			target=_copy_back, args=(local_url, origin), daemon=True,
			name='fman-archive-write-back'
		).start()

def write_back_on_change(local_url):
	"""
	For a registered copy, copies every later save of it back into the
	archive, until fman closes or the copy is deleted.
	"""
	origin = origin_of(local_url)
	if origin is None:
		return
	write_back = _WriteBack(local_url, origin)
	def run():
		while write_back.check():
			time.sleep(_POLL_SECONDS)
	Thread(target=run, daemon=True, name='fman-archive-write-back').start()
