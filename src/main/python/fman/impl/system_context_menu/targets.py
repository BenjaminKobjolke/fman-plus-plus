"""Decide which files a Windows shell menu may act on, or that none may."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuSource, ShellTarget, \
	TargetKind
from fman.impl.util.path import parent
from fman.url import as_human_readable, splitscheme
from typing import Optional, Tuple

import ntpath
import re

# Extensions took 4 seconds for this many, and a native call may take 5.
MAX_TARGET_COUNT = 1000
MAX_TARGET_CHARACTERS = 1_000_000

# Excludes \\server without a share and the device prefixes \\?\ and \\.\.
_DRIVE_OR_SHARE = re.compile(r'[a-zA-Z]:|\\\\(?![?.]\\)[^\\]+\\[^\\]+')

def resolve_target(source: MenuSource) -> Optional[ShellTarget]:
	"""None means that fman's ordinary menu must handle the whole request."""
	if not is_windows():
		return None
	urls = _get_item_urls(source)
	if urls is None or len(urls) > MAX_TARGET_COUNT:
		return None
	if urls:
		kind = TargetKind.ITEMS
	else:
		kind = TargetKind.BACKGROUND
		urls = (source.directory,)
	if sum(map(len, urls)) > MAX_TARGET_CHARACTERS:
		return None
	paths = tuple(map(_get_native_path, urls))
	if None in paths:
		return None
	target = ShellTarget(kind, paths)
	return target if is_valid_target(target) else None

def is_valid_target(target: ShellTarget) -> bool:
	"""Checked by fman before sending, and by the helper on receipt."""
	if target.kind == TargetKind.BACKGROUND and len(target.paths) != 1:
		return False
	return all(map(_is_literal_path, target.paths)) \
		and len(set(map(_get_parent, target.paths))) == 1

def _get_item_urls(source: MenuSource) -> Optional[Tuple[str, ...]]:
	if source.by_keyboard:
		if source.selected or source.cursor is None:
			return source.selected
		return source.cursor,
	if source.clicked is None:
		return ()
	return source.selected if source.clicked in source.selected else None

def _get_native_path(url: str) -> Optional[str]:
	scheme, url_path = splitscheme(url)
	if scheme != 'file://' or '\\' in url_path:
		return None
	return as_human_readable(url)

def _is_literal_path(path: str) -> bool:
	drive, root, tail = ntpath.splitroot(path)
	if not _DRIVE_OR_SHARE.fullmatch(drive) or tail and not root:
		return False
	# The shell would silently act on another file: it reads "a." as "a".
	return ntpath.normpath(path) == path and not ntpath.isreserved(path)

def _get_parent(path: str) -> str:
	# Not ntpath.dirname(...), which gives drives and shares no common parent.
	return parent(path.replace('\\', '/').rstrip('/'))
