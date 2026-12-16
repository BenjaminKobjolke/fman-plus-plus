"""
Theme files on disk, for the commands that make and edit themes inside fman
(Core's core/commands/theme_edit.py) and for the live reload
(impl/theme_watcher.py).

themes.py reads theme files forgivingly - a broken one is skipped so fman
always starts. This module is the strict side: it says *why* a file is
broken, finds the file that wins even when it is broken, and turns any theme
into a complete file a user can edit. See docs/THEMES.md.
"""
from collections import namedtuple
from fman.impl.glass import GLASS_KEY
from fman.impl.themes import DEFAULT_COLORS, FALLBACKS, _BACKGROUNDS_KEY, \
	_FADED, _FONT_KEY, _ICON_COLOR_KEY, _ICON_SIZE_KEY, _ICONS_KEY, \
	_OPACITY_KEY, _read_theme_json_with_dir, list_themes, resolve_colors
from fman.impl.util import is_below_dir
from os import makedirs
from os.path import dirname, exists, isabs, isfile, join, normpath
from shutil import copyfile

import json

_COLORS_KEY = 'colors'
_NON_COLOR_KEYS = (
	_OPACITY_KEY, _ICONS_KEY, _ICON_SIZE_KEY, _ICON_COLOR_KEY, _FONT_KEY,
	_BACKGROUNDS_KEY, GLASS_KEY
)
# Tokens that inherit from nothing. Naming each of them reproduces most of a
# theme's look while leaving the inheriting tokens free to follow them.
_ROOT_TOKENS = frozenset(
	token for token in DEFAULT_COLORS
	if token not in FALLBACKS and token not in _FADED
)

# Windows refuses these in a file name; a theme's name is its file name.
_ILLEGAL_NAME_CHARS = '\\/:*?"<>|'
NAME_EMPTY = 'Please enter a name for the theme.'
NAME_ILLEGAL_CHARS = 'A theme name cannot contain any of %s' % \
	' '.join(_ILLEGAL_NAME_CHARS)
NAME_BAD_END = 'A theme name cannot end in a dot or a space.'
NAME_EXISTS = "A theme called '%s' already exists."
NOT_AN_OBJECT = 'not a JSON object'

ThemeFileRead = namedtuple('ThemeFileRead', 'contents error')
ThemeFileRead.__doc__ = \
	'A theme file\'s JSON object, or None and the reason it is unusable.'
ThemeFileInfo = namedtuple('ThemeFileInfo', 'name user_file bundled')
ThemeFileInfo.__doc__ = \
	'A theme name, its user-owned file if present, and whether it is bundled.'

def list_theme_files(bundled_dirs, user_dir):
	"""Each available theme and the files that define or override it."""
	dirs = bundled_dirs + [user_dir]
	return [
		ThemeFileInfo(
			name,
			theme_file_path(name, [user_dir]),
			theme_file_path(name, bundled_dirs) is not None
		)
		for name in list_themes(dirs)
	]

def theme_file_path(name, dirs):
	"""
	The `<name>.json` that wins in `dirs` (later dirs win, like themes.py),
	or None. Chosen by existence, not validity: a broken user file is still
	the one the user is editing, so it is the one to watch.
	"""
	result = None
	for dir_ in dirs:
		path = join(dir_, name + '.json')
		if isfile(path):
			result = path
	return result

def read_theme_file(path):
	# Opened the way themes.py opens it, so what counts as broken here is
	# exactly what it would skip.
	try:
		with open(path, 'r') as f:
			contents = json.load(f)
	except (OSError, ValueError) as e:
		return ThemeFileRead(None, str(e))
	if not isinstance(contents, dict):
		return ThemeFileRead(None, NOT_AN_OBJECT)
	return ThemeFileRead(contents, None)

def export_theme(name, dirs):
	"""
	Theme `name` as a complete file: every color it names, every root color,
	and any further color needed to keep its exact look, plus its own
	non-color values as written (background paths stay relative).
	"""
	source = _read_theme_json_with_dir(name, dirs)[0]
	colors = source.get(_COLORS_KEY)
	result = {_COLORS_KEY: _export_colors(
		colors if isinstance(colors, dict) else {}
	)}
	for key in _NON_COLOR_KEYS:
		if key in source:
			result[key] = source[key]
	return result

def _export_colors(source_colors):
	target = resolve_colors({_COLORS_KEY: source_colors})
	named = (set(source_colors) & set(DEFAULT_COLORS)) | _ROOT_TOKENS
	# An inheriting token the source left at its own default would follow
	# its now-named parent instead; name it too. Each pass fixes at least
	# one token for good, so this ends within len(DEFAULT_COLORS) passes.
	while True:
		colors = {t: target[t] for t in DEFAULT_COLORS if t in named}
		resolved = resolve_colors({_COLORS_KEY: colors})
		wrong = [t for t in DEFAULT_COLORS if resolved[t] != target[t]]
		if not wrong:
			return colors
		named.add(wrong[0])

def write_theme(contents, source_dir, user_dir, name):
	"""
	Writes `contents` to `user_dir/<name>.json` and copies the background
	images it names relative to `source_dir` next to it. Never overwrites an
	image. Returns the path of the written file.
	"""
	makedirs(user_dir, exist_ok=True)
	path = join(user_dir, name + '.json')
	with open(path, 'w', encoding='utf-8') as f:
		json.dump(contents, f, indent='\t')
		f.write('\n')
	if source_dir is not None:
		_copy_background_images(contents, source_dir, user_dir)
	return path

def _copy_background_images(contents, source_dir, user_dir):
	entries = contents.get(_BACKGROUNDS_KEY)
	for entry in entries if isinstance(entries, list) else ():
		image = entry.get('image') if isinstance(entry, dict) else None
		if not isinstance(image, str) or not image or isabs(image):
			continue
		src = normpath(join(source_dir, image))
		dst = normpath(join(user_dir, image))
		# A "../" path would write outside the user's Themes folder.
		if not isfile(src) or exists(dst) or not is_below_dir(dst, user_dir):
			continue
		makedirs(dirname(dst), exist_ok=True)
		copyfile(src, dst)

def validate_theme_name(name, existing):
	"""The reason `name` cannot be a new theme's name, or None."""
	if not name.strip():
		return NAME_EMPTY
	if any(c in _ILLEGAL_NAME_CHARS for c in name):
		return NAME_ILLEGAL_CHARS
	if name.endswith(('.', ' ')):
		return NAME_BAD_END
	# Case-insensitive: on Windows "dracula.json" *is* "Dracula.json".
	if name.lower() in (theme.lower() for theme in existing):
		return NAME_EXISTS % name
	return None

def create_theme(name, source_name, dirs, user_dir):
	"""
	Writes theme `source_name` to `user_dir` as new theme `name` and returns
	its path. Raises ValueError with the reason for an unusable name.
	"""
	error = validate_theme_name(name, list_themes(dirs))
	if error is not None:
		raise ValueError(error)
	return _write_export(source_name, name, dirs, user_dir)

def get_editable_theme_file(name, dirs, user_dir):
	"""
	The user's own file for theme `name`, written from the bundled one (or
	from fman's defaults) first when there is none. A user file shadows the
	bundled one, so editing the copy edits the theme.
	"""
	path = join(user_dir, name + '.json')
	if isfile(path):
		return path
	return _write_export(name, name, dirs, user_dir)

def _write_export(source_name, name, dirs, user_dir):
	source_dir = _read_theme_json_with_dir(source_name, dirs)[1]
	return write_theme(
		export_theme(source_name, dirs), source_dir, user_dir, name
	)
