"""Stand-in text editor for isolated UI sessions.

fman runs it like a real editor (for example from Edit theme). It only records
which file fman asked to edit, in a receipt in the session folder; it never
changes the file. The driver's `editor-file` command does the editing.
"""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from fixtures import TEST_EDITOR_RECEIPT

_IS_WINDOWS = os.name == 'nt'
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def editor_python() -> str:
	python = os.environ.get('FMAN_PYTHON', sys.executable)
	if _IS_WINDOWS:
		# pythonw opens no console window that could take focus from fman.
		pythonw = Path(python).with_name('pythonw.exe')
		if pythonw.exists():
			return str(pythonw)
	return python


def _literal(argument: str) -> str:
	# fman formats every editor argument with {file}, so braces must be doubled.
	return argument.replace('{', '{{').replace('}', '}}')


def test_editor_setting(session_root: Path | str) -> dict[str, list[str]]:
	arguments = [
		str(Path(__file__).resolve()), '--session-root', str(Path(session_root)),
	]
	return {'args': [
		editor_python(), *map(_literal, arguments), '{file}',
	]}


def with_test_editor(
	core_settings: dict[str, object] | None, session_root: Path | str,
) -> dict[str, object]:
	settings = dict(core_settings or {})
	if 'editor' in settings:
		raise ValueError('--test-editor cannot be combined with an "editor" '
			'key in --core-settings.')
	settings['editor'] = test_editor_setting(session_root)
	return settings


def profile_file(path: Path | str, session_root: Path | str) -> Path:
	requested = Path(path)
	try:
		file_stat = requested.lstat()
		resolved = requested.resolve(strict=True)
		profile = (Path(session_root) / 'profile').resolve(strict=True)
	except OSError as error:
		raise ValueError('The test editor accepts only existing files in '
			'the session profile: %s' % error) from error
	if requested.is_symlink() or getattr(
			file_stat, 'st_file_attributes', 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
		raise ValueError('The test editor refuses linked files.')
	if not resolved.is_file() or not resolved.is_relative_to(profile):
		raise ValueError('The test editor accepts only regular files in the '
			'session profile.')
	return resolved


def write_json_atomic(path: Path, data: object) -> None:
	write_text_atomic(path, json.dumps(data, indent=2) + '\n')


def write_text_atomic(path: Path, text: str) -> None:
	path = Path(path)
	with tempfile.NamedTemporaryFile(
		mode='w', encoding='utf-8', newline='\n', dir=path.parent,
		prefix='.%s.' % path.name, delete=False,
	) as temporary:
		temporary.write(text)
		temporary_path = Path(temporary.name)
	try:
		os.replace(temporary_path, path)
	finally:
		temporary_path.unlink(missing_ok=True)


def record_file(requested: Path | str, session_root: Path | str) -> Path:
	path = profile_file(requested, session_root)
	write_json_atomic(
		Path(session_root) / TEST_EDITOR_RECEIPT, {'path': str(path)})
	return path


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser()
	parser.add_argument('--session-root', required=True)
	parser.add_argument('file')
	args = parser.parse_args(argv)
	try:
		record_file(args.file, args.session_root)
		return 0
	except (OSError, ValueError) as error:
		print(str(error), file=sys.stderr)
		return 1


if __name__ == '__main__':
	sys.exit(main())
