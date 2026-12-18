"""Edit the file the test editor received, for checks like Edit theme.

`launch --test-editor` makes fman hand files to `test_editor.py`, which leaves
a receipt naming the file. This module reads that file, applies dotted-key
sets and removes to its JSON object or replaces it with exact text, saves it
by atomic replace (or in place) and waits for fman's theme reload message.
"""

from dataclasses import asdict
import json
from pathlib import Path

from fixtures import TEST_EDITOR_RECEIPT
from atomic_files import write_text_atomic
from test_editor import profile_file
from theme_reload import status_texts, wait_for_theme_reload

_MISSING = object()


def _key_path(text: str) -> list[str]:
	keys = text.split('.')
	if not all(keys):
		raise ValueError('Invalid key path: %r.' % text)
	return keys


def parse_assignment(text: str) -> tuple[list[str], object]:
	key, separator, raw_value = text.partition('=')
	if not separator:
		raise ValueError('Expected KEY=VALUE, got %r.' % text)
	try:
		value = json.loads(raw_value)
	except ValueError:
		value = raw_value
	return _key_path(key), value


def _set(data: dict, keys: list[str], value: object) -> None:
	for key in keys[:-1]:
		data = data.setdefault(key, {})
		if not isinstance(data, dict):
			raise ValueError('%r is not an object.' % key)
	data[keys[-1]] = value


def _remove(data: dict, keys: list[str]) -> bool:
	for key in keys[:-1]:
		data = data.get(key)
		if not isinstance(data, dict):
			return False
	return data.pop(keys[-1], _MISSING) is not _MISSING


def _opened_file(session: dict) -> Path:
	session_root = Path(session['profile']).parent
	receipt_path = session_root / TEST_EDITOR_RECEIPT
	try:
		receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
		path = receipt['path']
	except (OSError, ValueError, KeyError, TypeError) as error:
		raise RuntimeError('No file was opened with the test editor. Launch '
			'with --test-editor and run Edit theme (or another Edit command) '
			'first.') from error
	return profile_file(path, session_root)


def _json_object(text: str) -> dict | None:
	try:
		contents = json.loads(text)
	except ValueError:
		return None
	return contents if isinstance(contents, dict) else None


def edit_file(
	session: dict, sets: list[str], removes: list[str],
	text: str | None = None, atomic: bool = True,
) -> dict:
	if text is not None and (sets or removes):
		raise ValueError('--text cannot be combined with --set or --remove.')
	path = _opened_file(session)
	assignments = [parse_assignment(item) for item in sets]
	removals = [(item, _key_path(item)) for item in removes]
	new_text = path.read_text(encoding='utf-8')
	contents = _json_object(new_text)
	removed = {}
	if text is not None:
		new_text, contents, changed = text, _json_object(text), True
	elif assignments or removals:
		if contents is None:
			raise ValueError('%s does not hold a JSON object; use --text to '
				'replace it.' % path)
		for keys, value in assignments:
			_set(contents, keys, value)
		removed = {item: _remove(contents, keys) for item, keys in removals}
		changed = bool(assignments) or any(removed.values())
		new_text = json.dumps(contents, indent=2) + '\n'
	else:
		changed = False
	if changed:
		if atomic:
			write_text_atomic(path, new_text)
		else:
			path.write_text(new_text, encoding='utf-8', newline='')
	return {
		'path': str(path), 'changed': changed, 'removed': removed,
		'contents': contents, 'text': new_text, 'atomic': atomic,
	}


def run_editor_file(args, session: dict, api) -> dict:
	writes = args.text is not None or args.set or args.remove
	before = status_texts(session, api) if writes else None
	result = edit_file(
		session, args.set or [], args.remove or [], args.text,
		atomic=not args.in_place)
	reload = None
	if result['changed']:
		reload = wait_for_theme_reload(session, api, before, args.settle)
	result['reload'] = None if reload is None else asdict(reload)
	return result
