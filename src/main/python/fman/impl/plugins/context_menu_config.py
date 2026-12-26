"""Validate a plugin's context menu configuration before it is used."""

from collections.abc import Collection
from fman.impl.context_menu_entries import MAX_MENU_DEPTH, MAX_MENU_ENTRIES, \
	SEPARATOR_CAPTION
from fman.impl.plugins.util import describe_type

import json


def sanitize_context_menu(
	cm: object, file_name: str, available_commands: Collection[str]
) -> tuple[list[dict], list[str]]:
	if not isinstance(cm, list):
		return [], [(
			'Error: %s should be a list [...], not %s.'
			% (file_name, describe_type(cm))
		)]
	sanitizer = _MenuSanitizer(file_name, available_commands)
	return sanitizer.entries(cm), sanitizer.errors


class _MenuSanitizer:
	"""Validate one configuration with a budget shared across all branches."""

	def __init__(self, file_name: str, available_commands: Collection[str]):
		self._file_name = file_name
		self._available_commands = available_commands
		self._entry_count = 0
		self.errors: list[str] = []

	def entries(self, items: list, depth: int = 0) -> list[dict]:
		result = []
		for item in items:
			self._entry_count += 1
			if self._entry_count > MAX_MENU_ENTRIES:
				if self._entry_count == MAX_MENU_ENTRIES + 1:
					self._error(f'A menu is limited to {MAX_MENU_ENTRIES} entries.')
				break
			parsed = self._entry(item, depth)
			if parsed is not None:
				result.append(parsed)
		return result

	def _entry(self, item: object, depth: int) -> dict | None:
		file_name = self._file_name
		errors = self.errors
		if not isinstance(item, dict):
			errors.append(
				'Error in %s: Element %s should be a dict {...}, not %s.' %
				(file_name, json.dumps(item), describe_type(item))
			)
			return None
		if isinstance(item.get('id'), (dict, list)):
			self._error('A menu group "id" must be a scalar value.')
			return None
		if 'children' in item:
			return self._submenu(item, depth)
		caption = item.get('caption')
		if caption is not None and not isinstance(caption, str):
			self._error('A menu "caption" must be text.')
			return None
		command = item.get('command')
		if command:
			if not self._is_valid_command(item, caption, command):
				return None
		else:
			if not caption:
				errors.append(
					'Error in %s: Element %s should specify at least a '
					'"command" or a "caption".' % (file_name, json.dumps(item))
				)
				return None
			if caption != SEPARATOR_CAPTION:
				errors.append(
					'Error in %s, element %s: Unless the caption is "-", you '
					'must specify a "command".' % (file_name, json.dumps(item))
				)
				return None
		return item

	def _is_valid_command(
		self, item: dict, caption: str | None, command: object
	) -> bool:
		file_name = self._file_name
		errors = self.errors
		if caption == SEPARATOR_CAPTION:
			errors.append(
				'Error in %s, element %s: "command" cannot be used when '
				'the caption is "-".' % (file_name, json.dumps(item))
			)
			return False
		if not isinstance(command, str) or command not in self._available_commands:
			errors.append(
				'Error in %s: Command %s referenced in element %s does not '
				'exist.' %
				(file_name, json.dumps(command), json.dumps(item))
			)
			return False
		if 'shortcut_command' in item:
			shortcut_command = item['shortcut_command']
			if not isinstance(shortcut_command, str) or \
					shortcut_command not in self._available_commands:
				errors.append(
					'Error in %s: "shortcut_command" must name an available '
					'command.' % file_name
				)
				return False
		args = item.get('args')
		if args is not None and not isinstance(args, dict):
			errors.append(
				'Error in %s: "args" must be a dict {...}, not %s.'
				% (file_name, describe_type(args))
			)
			return False
		return True

	def _submenu(self, item: dict, depth: int) -> dict | None:
		caption, children = item.get('caption'), item['children']
		if not isinstance(caption, str) or not caption.strip() \
				or caption == SEPARATOR_CAPTION:
			self._error('A submenu needs a non-empty "caption" other than "-".')
		elif {'command', 'args', 'shortcut_command'}.intersection(item):
			self._error('A submenu cannot combine "children" with command fields.')
		elif not isinstance(children, list):
			self._error('A submenu must specify "children" as a list [...].')
		elif depth >= MAX_MENU_DEPTH:
			self._error(f'A submenu exceeds the maximum depth of {MAX_MENU_DEPTH}.')
		else:
			return {**item, 'children': self.entries(children, depth + 1)}
		return None

	def _error(self, message: str) -> None:
		self.errors.append(f'Error in {self._file_name}: {message}')
