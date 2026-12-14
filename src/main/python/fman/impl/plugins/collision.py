"""Two plugins ship a package of the same name: which copy to offer removing.

Package names are global (sys.modules), so only one copy can be used. The
usual case is the same plugin installed twice: once from a release under
Plugins/Third-party, once as a working copy under Plugins/User. The release
copy is the one to keep, because Install plugin recorded where it came from
and can update it.
"""
from fman import DATA_DIRECTORY, PLATFORM, translate
from fman.fs import move_to_trash
from fman.impl.util import is_below_dir
from fman.localization_keys import TRASH_LABEL_RECYCLE_BIN, TRASH_LABEL_TRASH
from fman.url import as_url
from os.path import basename, dirname, join
from typing import Optional, Sequence

import json

RELOAD_PLUGINS_COMMAND = 'reload_plugins'
_INIT_FILE = '__init__.py'
COLLISION_HEADLINE = 'Two plugins contain a package named %r:'
_RELEASE = 'installed release %s'
_LOCAL_COPY = 'local copy'
_SUGGESTION = 'Only one of them can be used. Remove the local copy %s?'
_NO_SUGGESTION = 'Only one of them can be used. Which one should be removed?'


def removable_plugin_dir(init_file: Optional[str]) -> Optional[str]:
	"""The plugin folder of a package's __init__.py, if the user installed it.

	A plugin package may also clash with Core or a standard library package;
	those folders must never be offered for removal.
	"""
	if not init_file or basename(init_file) != _INIT_FILE:
		return None
	plugin_dir = dirname(dirname(init_file))
	if is_below_dir(plugin_dir, join(DATA_DIRECTORY, 'Plugins')):
		return plugin_dir
	return None


def installed_ref(plugin_dir: str) -> str:
	"""The release a plugin was installed from, or '' for a local copy."""
	# Same rule as core.plugin_updates.installed_ref, which fman.impl cannot
	# import: Core is a plugin loaded at runtime.
	try:
		with open(join(plugin_dir, 'Plugin.json'), encoding='utf-8') as file:
			metadata = json.load(file)
		if not isinstance(metadata, dict):
			return ''
		ref = metadata.get('ref') or metadata.get('version')
		return ref if isinstance(ref, str) else ''
	except (OSError, UnicodeError, ValueError, TypeError):
		return ''


def suggest_removal(plugin_dirs: Sequence[str]) -> Optional[str]:
	"""The local copy, when exactly one of the copies is a release install."""
	local = [plugin_dir for plugin_dir in plugin_dirs if not installed_ref(plugin_dir)]
	if len(local) == len(plugin_dirs) - 1:
		return local[0]
	return None


def short_label(plugin_dir: str) -> str:
	"""Parent and plugin folder, eg. User\\Fav: both copies often share a name."""
	return join(basename(dirname(plugin_dir)), basename(plugin_dir))


def collision_message(
	package_name: str, plugin_dirs: Sequence[str], suggested: Optional[str]
) -> str:
	lines = [COLLISION_HEADLINE % package_name, '']
	for plugin_dir in plugin_dirs:
		ref = installed_ref(plugin_dir)
		origin = _RELEASE % ref if ref else _LOCAL_COPY
		lines.append('%s (%s)' % (plugin_dir, origin))
	lines.append('')
	if suggested:
		lines.append(_SUGGESTION % short_label(suggested))
	else:
		lines.append(_NO_SUGGESTION)
	return '\n'.join(lines)


def trash_name() -> str:
	# Same as core.commands.deletion._trash_name.
	key = TRASH_LABEL_RECYCLE_BIN if PLATFORM == 'Windows' else TRASH_LABEL_TRASH
	return translate(key)


def remove_plugin_copy(plugin_support, plugin_dir: str) -> None:
	"""Unload a plugin, move its folder to the trash and reload all plugins.

	The trash, not a delete: a copy under Plugins/User is often a git working
	copy with unpushed work. Reloading puts the kept copy's package back into
	sys.modules, which the removed copy had overwritten.
	"""
	try:
		plugin_support.unload_plugin(plugin_dir)
	except ValueError:
		pass
	try:
		move_to_trash(as_url(plugin_dir))
	finally:
		plugin_support.run_application_command(RELOAD_PLUGINS_COMMAND)
