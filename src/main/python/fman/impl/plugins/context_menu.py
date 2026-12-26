"""Load configured plugin context menus and bind them to pane actions."""
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from fbs_runtime.platform import is_mac
from fman.impl.context_menu_entries import MENU_SEPARATOR, SEPARATOR_CAPTION, \
	MenuEntry, Submenu
from fman.impl.plugins.context_menu_config import sanitize_context_menu \
	as sanitize_context_menu
from fman.impl.plugins.util import ordered_set
from typing import TYPE_CHECKING

if TYPE_CHECKING:
	from fman import DirectoryPane

@dataclass(frozen=True)
class _LoadedMenu:
	config: object
	file_name: str
	entries: list[dict]


class ContextMenuProvider:

	FILE_CONTEXT = 'file'
	FOLDER_CONTEXT = 'folder'

	def __init__(self, panecmd_registry, appcmd_registry, key_bindings):
		self._panecmd_registry = panecmd_registry
		self._appcmd_registry = appcmd_registry
		self._key_bindings = key_bindings
		self._loaded_menus: dict[str, list[_LoadedMenu]] = {}
	def load(self, config: object, file_name: str, context: str) -> list[str]:
		available_commands = self._panecmd_registry.get_commands() | \
							 self._appcmd_registry.get_commands()
		sanitized, errors = \
			sanitize_context_menu(config, file_name, available_commands)
		self._loaded_menus.setdefault(context, []).insert(
			0, _LoadedMenu(config, file_name, sanitized)
		)
		return errors
	def unload(self, config: object, file_name: str, context: str) -> None:
		"""ExternalPlugin passes back the original, unsanitized configuration."""
		menus = self._loaded_menus.get(context, [])
		for i, menu in enumerate(menus):
			if menu.config is config and menu.file_name == file_name:
				del menus[i]
				break
	def get_context_menu(
		self, pane: 'DirectoryPane', file_under_mouse: str | None = None
	) -> Iterable[MenuEntry]:
		context = self.FOLDER_CONTEXT if file_under_mouse is None \
			else self.FILE_CONTEXT
		entries = [
			entry for menu in self._loaded_menus.get(context, [])
			for entry in menu.entries
		]
		entries_per_id = self._group_by_id(entries)
		visible_groups = []
		for id_ in self._get_group_order(entries):
			group = entries_per_id.get(id_, ())
			visible_entries = []
			for entry in group:
				parsed = self._parse_entry(entry, pane, file_under_mouse)
				if parsed is not None:
					visible_entries.append(parsed)
			if visible_entries:
				visible_groups.append(visible_entries)
		return self._join_iterables(MENU_SEPARATOR, visible_groups)
	def _group_by_id(self, entries):
		groups = []
		id_ = None
		group = []
		def end_group():
			if group:
				groups.append((id_, list(group)))
				group.clear()
		for entry in entries:
			if 'id' in entry:
				end_group()
				id_ = entry['id']
			if entry.get('caption') != SEPARATOR_CAPTION:
				group.append(entry)
		end_group()
		result = OrderedDict()
		for id_, group in groups:
			result[id_] = group + result.get(id_, [])
		return result
	def _get_group_order(self, entries):
		"""
		Suppose the default context menu is
		 * a
		 * b
		 * c1.
		Further suppose that the user wants to add an entry c2 to group "c".
		He does this by adding c2 to Context Menu.json. Due to the way JSON
		files are loaded by fman, this results in the following order:
		 * c2
		 * a
		 * b
		 * c1
		At this point, #_group_by_id(...) below has turned this into:
		 * [c1, c2]
		 * a
		 * b
		But we want the c's to appear at the end of the context menu.
		The following lines achieve this by preserving the original order:
		"""
		ids = [e['id'] for e in entries if 'id' in e]
		has_none = entries and 'id' not in entries[0]
		if has_none:
			ids.insert(0, None)
		return reversed(ordered_set(reversed(ids)))
	def _parse_entry(self, entry, pane, file_under_mouse) -> MenuEntry | None:
		caption = entry.get('caption')
		if caption == SEPARATOR_CAPTION:
			return MENU_SEPARATOR
		if 'children' in entry:
			return self._parse_submenu(entry, pane, file_under_mouse)
		cmd_name = entry['command']
		if cmd_name in pane.get_commands():
			if not self._panecmd_registry.is_command_visible(
				cmd_name, pane, file_under_mouse
			):
				return None
			def run_command(cmd_name, args):
				self._panecmd_registry.execute_command(
					cmd_name, args, pane, file_under_mouse
				)
			caption = caption or pane.get_command_aliases(cmd_name)[0]
		else:
			run_command = self._appcmd_registry.execute_command
			caption = caption or \
					  self._appcmd_registry \
						  .get_command_aliases(cmd_name)[0]
		args = entry.get('args', {})
		callback = lambda: run_command(cmd_name, args)
		shortcut = next(self._get_shortcuts_for_command(cmd_name), '')
		if not shortcut and 'shortcut_command' in entry:
			shortcut = next(
				self._get_shortcuts_for_command(entry['shortcut_command']), ''
			)
		return caption, shortcut, callback
	def _parse_submenu(self, entry, pane, file_under_mouse) -> Submenu | None:
		children = []
		separator_pending = False
		for child in entry['children']:
			parsed = self._parse_entry(child, pane, file_under_mouse)
			if parsed is None:
				continue
			if parsed == MENU_SEPARATOR:
				separator_pending = bool(children)
				continue
			if separator_pending:
				children.append(MENU_SEPARATOR)
				separator_pending = False
			children.append(parsed)
		if children:
			return Submenu(entry['caption'], tuple(children))
		return None
	def _get_shortcuts_for_command(self, command):
		for binding in self._key_bindings.get_sanitized_bindings():
			if binding['command'] != command:
				continue
			shortcut = binding['keys'][0]
			if is_mac():
				shortcut = _insert_mac_key_symbols(shortcut)
			yield shortcut
	def _join_iterables(self, separator, iterables):
		is_first = True
		for arr in iterables:
			if not is_first:
				yield separator
			yield from arr
			is_first = False

# Copied from the Core plugin:
def _insert_mac_key_symbols(shortcut):
	keys = shortcut.split('+')
	return ''.join(_KEY_SYMBOLS_MAC.get(key, key) for key in keys)

# Copied from the Core plugin:
_KEY_SYMBOLS_MAC = {
	'Cmd': '⌘', 'Alt': '⌥', 'Ctrl': '⌃', 'Shift': '⇧', 'Backspace': '⌫',
	'Up': '↑', 'Down': '↓', 'Left': '←', 'Right': '→', 'Enter': '↩'
}
