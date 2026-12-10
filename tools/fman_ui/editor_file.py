"""Edit the file the test editor received, for checks like Edit theme.

`launch --test-editor` makes fman hand files to `test_editor.py`, which leaves
a receipt naming the file. This module reads that file's JSON object, applies
dotted-key sets and removes, and saves it by atomic replace so fman's file
watchers see one complete write.
"""

import json
from pathlib import Path

from fixtures import TEST_EDITOR_RECEIPT
from test_editor import profile_file, write_json_atomic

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


def edit_file(session: dict, sets: list[str], removes: list[str]) -> dict:
	path = _opened_file(session)
	assignments = [parse_assignment(text) for text in sets]
	removals = [(text, _key_path(text)) for text in removes]
	contents = json.loads(path.read_text(encoding='utf-8'))
	if not isinstance(contents, dict):
		raise ValueError('%s does not hold a JSON object.' % path)
	for keys, value in assignments:
		_set(contents, keys, value)
	removed = {text: _remove(contents, keys) for text, keys in removals}
	changed = bool(assignments) or any(removed.values())
	if changed:
		write_json_atomic(path, contents)
	return {
		'path': str(path), 'changed': changed, 'removed': removed,
		'contents': contents,
	}


def run_editor_file(args, session: dict, settle) -> dict:
	result = edit_file(session, args.set or [], args.remove or [])
	if result['changed']:
		settle(args.settle)
	return result
