"""Programs named like documents, such as invoice.pdf.exe.

A classic malware trick: the visible name reads as a harmless document, the
real extension makes it run. fman flags such names in a warning color (even
with file coloring off) and asks before opening one.
"""
from collections.abc import Callable
import os.path

from core.settings import get_setting, SETTINGS_FILE
from fman import NO, YES, show_alert
from fman.impl.themes import FILE_DISGUISED_FG
from fman.url import basename


FLAG_SETTING = 'flag_disguised_programs'
CONFIRM_SETTING = 'confirm_disguised_programs'
_DEFAULT_ENABLED = True
# A security list, not a user color rule: kept apart from file_color_rules.
PROGRAM_EXTENSIONS = frozenset({
	'exe', 'scr', 'bat', 'cmd', 'com', 'pif', 'ps1', 'msi', 'vbs', 'js', 'jar',
	'hta', 'lnk'
})
DOCUMENT_EXTENSIONS = frozenset({
	'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'rtf', 'txt',
	'csv', 'jpg', 'jpeg', 'png', 'gif', 'bmp', 'mp3', 'mp4', 'wav', 'avi', 'mov',
	'zip', 'rar', '7z'
})


def disguised_as(name: str) -> str | None:
	"""Return the fake document extension of a disguised program, else None."""
	parts = name.lower().split('.')
	if len(parts) < 3 or parts[-1] not in PROGRAM_EXTENSIONS:
		return None
	fake_ext = parts[-2].strip()
	return fake_ext if fake_ext in DOCUMENT_EXTENSIONS else None


def _bool_setting(key: str) -> bool:
	value = get_setting(SETTINGS_FILE, key, _DEFAULT_ENABLED)
	return value if type(value) is bool else _DEFAULT_ENABLED


def is_flag_enabled() -> bool:
	return _bool_setting(FLAG_SETTING)


def is_confirm_enabled() -> bool:
	return _bool_setting(CONFIRM_SETTING)


def make_colorer() -> Callable[[str], str | None] | None:
	if not is_flag_enabled():
		return None
	return lambda url: FILE_DISGUISED_FG if disguised_as(basename(url)) else None


def confirm_open(paths: list[str]) -> list[str]:
	"""Drop each disguised program the user does not confirm opening."""
	names = [os.path.basename(path) for path in paths]
	if not any(disguised_as(name) for name in names) or not is_confirm_enabled():
		return paths
	return [
		path for path, name in zip(paths, names)
		if not disguised_as(name) or _confirmed(name)
	]


def _confirmed(name: str) -> bool:
	message = '%s looks like a .%s file but is a program (.%s). Run it anyway?' % (
		name, disguised_as(name), name.rsplit('.', 1)[-1].lower()
	)
	return bool(show_alert(message, YES | NO, NO) & YES)
