"""Codecs for the flat entry triples and submenu objects in helper requests."""

from fman.impl.context_menu_entries import MAX_MENU_DEPTH, MAX_MENU_ENTRIES, \
	SEPARATOR_CAPTION, Submenu, walk_menu_entries
from fman.impl.system_context_menu.models import MenuEntry, NativeMenuEntry

_CAPTION = 'caption'
_CHILDREN = 'children'

_WireLeaf = tuple[str, str, int | None]


def encode_entries(entries: tuple[NativeMenuEntry, ...]) -> list:
	_validate(entries)
	return [_encode(entry) for entry in entries]


def decode_entries(value: object) -> tuple[NativeMenuEntry, ...]:
	entries = _decode(value)
	_validate(entries)
	return entries


def _encode(entry: NativeMenuEntry) -> _WireLeaf | dict:
	if isinstance(entry, Submenu):
		return {
			_CAPTION: entry.caption,
			_CHILDREN: [_encode(child) for child in entry.children]
		}
	return entry.caption, entry.shortcut, entry.action_id


def _decode(value: object) -> tuple[NativeMenuEntry, ...]:
	if not isinstance(value, list):
		raise ValueError
	return tuple(_decode_entry(entry) for entry in value)


def _decode_entry(value: object) -> NativeMenuEntry:
	if isinstance(value, dict) and value.keys() == {_CAPTION, _CHILDREN}:
		return Submenu(value[_CAPTION], _decode(value[_CHILDREN]))
	if isinstance(value, list) and len(value) == 3:
		return MenuEntry(*value)
	raise ValueError


def _validate(entries: tuple[NativeMenuEntry, ...]) -> None:
	action_ids: set[int] = set()
	for index, (depth, entry) in enumerate(walk_menu_entries(entries), 1):
		if index > MAX_MENU_ENTRIES or not isinstance(entry.caption, str):
			raise ValueError
		if isinstance(entry, Submenu):
			if depth >= MAX_MENU_DEPTH or not entry.caption.strip() \
					or entry.caption == SEPARATOR_CAPTION or not any(
						isinstance(child, Submenu) or child.action_id is not None
						for child in entry.children
					):
				raise ValueError
			continue
		if not isinstance(entry.shortcut, str):
			raise ValueError
		action_id = entry.action_id
		if entry.caption == SEPARATOR_CAPTION:
			if action_id is not None:
				raise ValueError
		# Native menus report 0 for cancellation. JSON booleans are invalid IDs.
		elif type(action_id) is not int or action_id < 1 or action_id in action_ids:
			raise ValueError
		else:
			action_ids.add(action_id)
