"""Show the source and user-configured details of a palette command."""
from core.key_bindings import format_shortcut_hint, get_shortcuts_for_command
from fman import (
	OK, YES, get_command_plugin_dir, load_json, show_alert,
)
from fman.url import as_url
from os.path import abspath, basename, dirname, normcase, normpath


_SHIPPED_PLUGINS_DIR = dirname(dirname(dirname(abspath(__file__))))


def get_plugin_dir(command_name, is_application_command):
	plugin_dir = get_command_plugin_dir(command_name, is_application_command)
	if plugin_dir is None:
		return None
	if normcase(normpath(dirname(plugin_dir))) == normcase(
		normpath(_SHIPPED_PLUGINS_DIR)
	):
		return None
	return plugin_dir


def info_label(command_name, is_application_command):
	plugin_dir = get_plugin_dir(command_name, is_application_command)
	if plugin_dir is None:
		return 'Info: Built-in command'
	return 'Info: Plugin command - ' + basename(plugin_dir)


def show_command_info(
	pane, command_name, is_application_command, title, bindings_file
):
	plugin_dir = get_plugin_dir(command_name, is_application_command)
	plugin_name = basename(plugin_dir) if plugin_dir else None
	lines = [
		'Name: ' + title,
		'Command: ' + command_name,
		'Source: ' + (
			'Plugin - ' + plugin_name if plugin_name else 'Built-in'
		),
	]
	if plugin_dir:
		lines.append('Plugin directory: ' + plugin_dir)
	key_bindings = load_json(bindings_file, default=[])
	shortcuts = list(get_shortcuts_for_command(key_bindings, command_name))
	lines.append(
		'Shortcuts: ' + (format_shortcut_hint(shortcuts) or 'none')
	)
	from core.keyword_editor import get_editable_keywords

	keywords = get_editable_keywords(command_name)
	lines.append('Keywords: ' + (', '.join(keywords) or 'none'))
	text = '\n'.join(lines)
	if plugin_dir:
		if show_alert(
			text, OK | YES, OK,
			button_texts={YES: 'Open plugin directory'}
		) & YES:
			pane.set_path(as_url(plugin_dir))
			return True
	else:
		show_alert(text)
	return False
