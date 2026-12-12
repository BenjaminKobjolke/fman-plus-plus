"""Review plugin shortcut changes and pin refused commands in the user file.

fman loads the user's bindings at highest priority, so a pin there preserves
the command already assigned to a shortcut without changing plugin files.
"""
from dataclasses import dataclass
from core.key_bindings import KEY_BINDINGS_FILE, command_for_shortcut, parse_bindings
from core.plugin_binding_conflict_dialog import PluginBindingConflictDialog
from core.user_bindings import load_user_bindings, save_user_bindings
from fman import PLATFORM, load_json
from PyQt5.QtWidgets import QDialog

import json
import os


@dataclass(frozen=True)
class BindingConflict:
	shortcut: str
	current_command: str
	plugin_command: str


def find_conflicts(plugin_dir: str) -> list[BindingConflict]:
	"""Find plugin shortcuts that would replace the current effective command."""
	plugin_bindings = []
	for filename in (
		'Key Bindings (%s).json' % PLATFORM,
		'Key Bindings.json',
	):
		try:
			with open(os.path.join(plugin_dir, filename), encoding='utf-8') as file:
				bindings = json.load(file)
			if isinstance(bindings, list):
				plugin_bindings.extend(bindings)
		except (OSError, UnicodeDecodeError, json.JSONDecodeError):
			pass

	user_shortcuts = {
		shortcut for shortcut, _command in parse_bindings(
			load_user_bindings(KEY_BINDINGS_FILE)
		)
	}
	current_bindings = load_json(KEY_BINDINGS_FILE, default=[])
	seen_shortcuts = set()
	conflicts = []
	for shortcut, plugin_command in parse_bindings(plugin_bindings):
		if shortcut in seen_shortcuts:
			continue
		seen_shortcuts.add(shortcut)
		if shortcut in user_shortcuts:
			continue
		current_command = command_for_shortcut(current_bindings, shortcut)
		if current_command is not None and current_command != plugin_command:
			conflicts.append(BindingConflict(
				shortcut, current_command, plugin_command
			))
	return conflicts


def keep_current(conflicts: list[BindingConflict]) -> None:
	"""Pin refused shortcuts to their current commands in the user's file."""
	if not conflicts:
		return
	bindings = [
		{'keys': [conflict.shortcut], 'command': conflict.current_command}
		for conflict in conflicts
	]
	save_user_bindings(
		KEY_BINDINGS_FILE,
		bindings + load_user_bindings(KEY_BINDINGS_FILE),
	)


def review_plugin_bindings(plugin_dir: str) -> bool:
	"""Show the shortcut checklist before loading a plugin, if needed."""
	conflicts = find_conflicts(plugin_dir)
	if not conflicts:
		return True

	dialog = PluginBindingConflictDialog(os.path.basename(plugin_dir), conflicts)
	if dialog.exec_() != QDialog.Accepted:
		return False
	keep_current(dialog.refused_conflicts())
	return True
