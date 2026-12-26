"""
The common "get/set one key in a JSON settings file, None clears the key"
pattern - used by both the pane font-size feature
(core/commands/pane_view.py: pane_font_size in Core Settings.json) and the
text viewer's own font-size feature (core/textviewer_zoom.py:
text_viewer_font_size in Core Settings.json).

Also where the user's own copy of a settings file is found and read, for the
features that must tell the user's keys apart from the shipped defaults
(key bindings in core/user_bindings.py, Reset Core settings).
"""
import json
from copy import deepcopy
from os.path import join, splitext
from threading import RLock

from fman import DATA_DIRECTORY, PLATFORM, load_json, save_json

# The file Core's own features keep their settings in - named here, where the
# get/save pair lives, rather than spelled out by each module that uses it.
SETTINGS_FILE = 'Core Settings.json'
USER_SETTINGS_DIR = join(DATA_DIRECTORY, 'Plugins', 'User', 'Settings')
_SAVE_LOCK = RLock()

def get_setting(json_name, key, default=None):
	return load_json(json_name, default={}).get(key, default)

def save_setting(json_name, key, value):
	# value=None clears the key (falls back to whatever default the caller
	# uses when the key is absent) instead of writing a hard-coded default.
	with _SAVE_LOCK:
		# Config publishes the staged JSON to its cache after the disk write.
		settings = deepcopy(load_json(json_name, default={}))
		if value is None:
			settings.pop(key, None)
		else:
			settings[key] = value
		save_json(json_name, settings)

def user_settings_path(json_name: str, settings_dir: str = USER_SETTINGS_DIR) -> str:
	"""
	Where the user's own copy of `json_name` lives, e.g.
	.../Plugins/User/Settings/Key Bindings (Windows).json.
	"""
	# Mirrors Config.locate's platform-specific name (see that module): its
	# last candidate is what save_json writes to. Duplicated rather than
	# reached for, since Config is reachable only through the running plugin
	# support's private state.
	base, ext = splitext(json_name)
	return join(settings_dir, '%s (%s)%s' % (base, PLATFORM, ext))

def load_user_json(json_name: str, kind: type, settings_dir: str = USER_SETTINGS_DIR):
	"""
	The content of the user's own `json_name`, as a `kind` (list or dict).
	Empty if the file is absent or the user hand-edited it into something
	that isn't valid JSON of that kind.
	"""
	path = user_settings_path(json_name, settings_dir)
	try:
		with open(path, encoding='utf-8') as f:
			content = json.load(f)
	except (OSError, ValueError):
		return kind()
	return content if isinstance(content, kind) else kind()
