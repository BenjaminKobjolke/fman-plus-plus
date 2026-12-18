"""Move files to the macOS Trash and put them back for Undo.

NSFileManager reports where each item landed and every failure. The Finder
Apple Event that osxtrash sent did neither: a refused event (no Automation
permission, or a hardened-runtime build) left the file in place with no
error. The price is Finder's "Put Back", which only knows items Finder
itself trashed; fman's own Undo restores them instead.
"""
from dataclasses import dataclass
from fman.url import as_human_readable

import errno
import objc
import os

_SELECTOR = b'trashItemAtURL:resultingItemURL:error:'
_FOUNDATION = '/System/Library/Frameworks/Foundation.framework'


@dataclass(frozen=True)
class TrashedItem:
	original_path: str
	data_path: str


# Original path -> where it went, newest trashing wins. Like the undo
# history, it lives only as long as this fman session.
_trashed = {}
_file_manager = None


def move_to_trash(*paths):
	for path in paths:
		data_path = _trash(path)
		_trashed[path] = TrashedItem(path, data_path)


def find_entry(original_path):
	if original_path.startswith('file://'):
		original_path = as_human_readable(original_path)
	return _trashed.get(original_path)


def restore_entry(entry):
	if not os.path.lexists(entry.data_path):
		raise FileNotFoundError(
			errno.ENOENT, 'No longer in the Trash', entry.data_path
		)
	if os.path.lexists(entry.original_path):
		raise FileExistsError(
			errno.EEXIST, 'The original location is occupied',
			entry.original_path
		)
	os.rename(entry.data_path, entry.original_path)
	_trashed.pop(entry.original_path, None)


def _trash(path):
	url = objc.lookUpClass('NSURL').fileURLWithPath_(path)
	ok, result, error = _get_file_manager() \
		.trashItemAtURL_resultingItemURL_error_(url, None, None)
	if not ok:
		message = error.localizedDescription() if error else 'Unknown error'
		raise OSError(errno.EIO, str(message), path)
	return str(result.path())


def _get_file_manager():
	global _file_manager
	if _file_manager is None:
		objc.loadBundle('Foundation', {}, bundle_path=_FOUNDATION)
		# pyobjc-core alone lacks Foundation's metadata, which is what says
		# the last two arguments are out-parameters to return:
		out = {'type_modifier': objc._C_OUT}
		objc.registerMetaDataForSelector(
			b'NSFileManager', _SELECTOR, {'arguments': {3: out, 4: out}}
		)
		_file_manager = objc.lookUpClass('NSFileManager').defaultManager()
	return _file_manager
