"""The recordable demo scripts, keyed by ``--automation-demo <id>``.

Split out of ``demo.py`` so the player stays readable next to a registry that
grows with every recorded chapter. See ``docs/DEMOS.md`` for how to record
these and what each one is for.

Both panes are already positioned by the trailing paths on the command line
(``tools/create_media/run_fman_demo.bat``), so a script only drives the UI.
Three things every script here depends on:

- **Pane order.** ``core.Name.get_sort_value`` sorts directories first, then
  case-insensitively and naturally, so the seeded folder reads changelog.txt,
  config.json, data.csv, dummy.mp4, dummy_1..dummy_10.jpg, notes.md,
  readme.md, todo.txt - ``dummy.mp4`` before ``dummy_1.jpg`` because ``.``
  sorts before ``_``. Every ``Down`` count below is written against that.
- **Prompt timing.** ``Prompt`` selects its prefilled text only on its second
  ``paintEvent``, so every step that types into one waits >= 1.6 s first.
- **Return is only ever pressed** on a directory, on a ``.zip`` (which
  ``ArchiveOpenListener`` rewrites into "open directory"), or inside a
  dialog. Pressing it on a ``.jpg``/``.mp4`` would launch the Windows default
  application on top of the recording.
"""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey, Screenshot, TypeText,
)

from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS
from fman.impl.demo_scripts_features import FEATURE_CLIPS
from fman.impl.demo_scripts_launch import LAUNCH_CLIPS
from fman.impl.demo_scripts_listing import LISTING_CLIPS, select_theme_steps
from fman.impl.demo_scripts_properties import PROPERTIES_CLIPS
from fman.impl.demo_scripts_pack import PACK_CLIPS
from fman.impl.demo_scripts_file_mention import FILE_MENTION_CLIPS
from fman.impl.demo_scripts_drop import DROP_CLIPS
from fman.impl.demo_scripts_column_toggle import COLUMN_TOGGLE_CLIPS
from fman.impl.demo_scripts_archives import ARCHIVE_CLIPS
from fman.impl.demo_scripts_thumbnails import THUMBNAIL_CLIPS
from fman.impl.demo_scripts_copy_progress import COPY_PROGRESS_CLIPS
from fman.impl.demo_scripts_delete_progress import DELETE_PROGRESS_CLIPS
from fman.impl.demo_scripts_narrow_columns import NARROW_COLUMNS_CLIPS
from fman.impl.demo_scripts_tour import TOUR_CHAPTERS
from fman.impl.demo_scripts_terminal import TERMINAL_CLIPS
from fman.impl.demo_scripts_visual_validation import VISUAL_VALIDATION_CLIPS
from fman.impl.demo_scripts_large_local import LARGE_LOCAL_CLIPS
from fman.impl.demo_scripts_folder_colors import FOLDER_COLOR_CLIPS
from fman.impl.demo_scripts_item_colors import ITEM_COLOR_CLIPS
from fman.impl.demo_scripts_window_background import WINDOW_BACKGROUND_CLIPS
from fman.impl.demo_scripts_window_glass import WINDOW_GLASS_CLIPS
from fman.impl.demo_scripts_theme_guide import THEME_GUIDE_CLIPS
from fman.impl.demo_scripts_plugin_binding_conflicts import \
	PLUGIN_BINDING_CONFLICT_CLIPS
from fman.impl.demo_scripts_plugin_updates import PLUGIN_UPDATE_CLIPS
from fman.impl.demo_scripts_command_error import COMMAND_ERROR_CLIPS
from fman.impl.demo_scripts_file_mention_limit import FILE_MENTION_LIMIT_CLIPS
from fman.impl.demo_scripts_goto_network import GOTO_NETWORK_CLIPS
from fman.impl.demo_scripts_macos_setup import MACOS_SETUP_CLIPS
from fman.impl.demo_scripts_selection import SELECTION_CLIPS
from fman.impl.demo_scripts_locked_delete import LOCKED_DELETE_CLIPS
from fman.impl.demo_scripts_system_context_menu import \
	SYSTEM_CONTEXT_MENU_CLIPS
from fman.impl.demo_scripts_typing_delay import TYPING_DELAY_CLIPS
from fman.impl.demo_scripts_manual_sync import MANUAL_SYNC_CLIPS
from fman.impl.demo_scripts_describe_changes import DESCRIBE_CHANGES_CLIPS

# Every recording starts opaque: a translucent window blends the desktop into
# the text and makes the clips hard to read on the website.
# Forced in application_context._run_demo rather than read from the demo
# profile: a take must never inherit whatever the recordist last picked.
DEMO_OPACITY = 1.0

# The themes demo has no entry in DEMOS: its steps are built per run from the
# themes that are actually installed, so a new ``Themes/*.json`` reaches the
# recording without an edit here. See ``build_themes_script``.
THEMES_DEMO_ID = 2
# How long a theme stays on screen before its still is taken - and, once the
# stills are joined by tools/create_media/build_themes.py, how long it is on
# screen in the GIF.
THEME_HOLD_S = 2.0

DEMOS = {
	1: DemoScript(
		id=1,
		name='overview',
		steps=(
			Pause(0.8),
			Screenshot('panes'),
			# Preview a file in the OTHER pane with fman's internal viewer,
			# while the left pane's list stays visible. Row 0 sorts to the
			# video; one Down lands on the first image.
			PressKey('Down'), Pause(0.4),
			# Open the palette, then type the command + Return to run it.
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Command('view in other'),  # palette alias 'View in other pane'
			Pause(1.0),
			Screenshot('view-image'),
			# Inline name filter: typing activates fman's FilterBar.
			TypeText('dummy_1'), Pause(0.6),
			Screenshot('filter'),
			PressKey('Escape'), Pause(0.3),
			# A real command run from the palette: select every file. The
			# still is taken while the palette is open, because the README's
			# feature grid shows the palette itself.
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Screenshot('command-palette'),
			Command('select all'),
			Pause(0.8),
			Screenshot('select-all'),
			Pause(1.0),
			# Window opacity is palette-only (no default key binding), so the
			# palette is the only way to show it at all. 'Opacity' is an alias
			# of Set window opacity. The window records opaque (DEMO_OPACITY),
			# so the picker goes translucent first: '80' matches just the
			# '80%' preset, '100' just the '100%' one.
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Command('opacity'), Pause(1.2),
			Command('80'), Pause(1.8),
			# A few moves while translucent, so the difference reads in motion
			# and not only in a still frame.
			PressKey('Ctrl+D'), Pause(0.8),
			PressKey('Down'), Pause(0.5),
			PressKey('Down'), Pause(0.5),
			PressKey('Up'), Pause(1.0),
			# ... and back to where the recording started.
			PressKey('Ctrl+Shift+P'), Pause(0.5),
			Command('opacity'), Pause(1.2),
			Command('100'), Pause(1.8),
		),
	),
}

# The tour chapters live in their own module; merged in below so
# ``--automation-demo <id>`` still resolves every demo from one registry.
DEMOS.update(TOUR_CHAPTERS)

# Standalone feature clips live in their own module, like the tour chapters.
DEMOS.update(FEATURE_CLIPS)

# Demos of a THIRD-PARTY plugin, for the README's plugin list and the plugin's
# own README. Their own prefix, not feature-*: they film software this repo does
# not ship, so they carry a prerequisite no other demo has - the plugin has to be
# installed, and run_fman_demo.bat seeds it back into the wiped demo profile.
# tools/demo_build_plugin_gifs.bat encodes them; see docs/DEMOS_PLUGINS.md.
PLUGIN_CLIPS = {
	10: DemoScript(
		id=10,
		name='plugin-matrix-rain',
		steps=(
			Pause(1.5),
			# MatrixRain has no "both panes" command - only "Matrix rain" (this
			# pane, takes focus) and "Matrix rain in other pane" (focus stays
			# put). Running the other-pane one FIRST is what gives one pane then
			# both, and it also leaves the keyboard in the left file list for
			# every palette step below: MatrixRainView.keyPressEvent swallows
			# Escape/Return/Backspace/Tab, and whether Ctrl+Shift+P reaches
			# Core's palette from inside the mounted rain is untested.
			#
			# Every query here EQUALS one command's alias, so it lands in the
			# palette's exact-match bucket (match_titles_or_keywords, bucket 0)
			# ahead of every fuzzy tier - no shortest-title tie-break involved.
			PressKey('Ctrl+Shift+P'), Pause(1.0),
			Command('matrix rain in other pane'), Pause(2.5),
			Pause(4.0),                        # ... the right pane alone
			# Transparency is 0 in a fresh demo profile (the plugin's settings
			# live under Plugins\User\Settings, which the launcher wipes), so
			# the prompt always opens on the same value.
			PressKey('Ctrl+Shift+P'), Pause(1.0),
			Command('matrix rain transparency'), Pause(1.8),
			PressKey('Ctrl+A'), Pause(0.4),
			TypeText('70'), Pause(0.8),
			# remount_rain_where_showing() re-mounts every raining pane, so the
			# file list underneath shows through without touching that pane.
			PressKey('Return'), Pause(3.0),
			PressKey('Ctrl+Shift+P'), Pause(1.0),
			Command('matrix rain'), Pause(2.5),
			Pause(5.0),                        # ... and now both panes
			PressKey('Escape'), Pause(1.5),    # closes this pane's rain only
			PressKey('Tab'), Pause(1.2),
			PressKey('Escape'), Pause(1.5),
			Pause(1.0),
		),
	),
}

DEMOS.update(PLUGIN_CLIPS)

# Dialog stills let the automated visual check judge dialog changes.
DEMOS.update(DIALOG_CLIPS)
DEMOS.update(PROPERTIES_CLIPS)

# Listing stills let the visual check judge the file list's look.
DEMOS.update(LISTING_CLIPS)

# The single-instance launch demo needs the primary process to accept forwards.
DEMOS.update(LAUNCH_CLIPS)

# Pack stills let the visual check judge archive creation changes.
DEMOS.update(PACK_CLIPS)

# File-mention stills let the visual check judge exclusion command changes.
DEMOS.update(FILE_MENTION_CLIPS)
# Drop stills let the visual check judge plugin drop handling.
DEMOS.update(DROP_CLIPS)

# Column-toggle stills let the visual check judge plugin column visibility.
DEMOS.update(COLUMN_TOGGLE_CLIPS)

# Archive and sort stills let the visual check judge archive browsing and name sorting.
DEMOS.update(ARCHIVE_CLIPS)

# Thumbnail stills let the visual check judge the image preview feature.
DEMOS.update(THUMBNAIL_CLIPS)

# Copy-progress stills let the visual check judge the active progress window.
DEMOS.update(COPY_PROGRESS_CLIPS)
DEMOS.update(DELETE_PROGRESS_CLIPS)
DEMOS.update(NARROW_COLUMNS_CLIPS)
DEMOS.update(TERMINAL_CLIPS)
DEMOS.update(VISUAL_VALIDATION_CLIPS)
DEMOS.update(LARGE_LOCAL_CLIPS)
# Folder-colour stills let the visual check judge coloured folder names.
DEMOS.update(FOLDER_COLOR_CLIPS)
DEMOS.update(ITEM_COLOR_CLIPS)
# Window-background stills let the visual check judge what Windows paints
# before Qt draws, which Qt's own stills never show.
DEMOS.update(WINDOW_BACKGROUND_CLIPS)
DEMOS.update(WINDOW_GLASS_CLIPS)
DEMOS.update(PLUGIN_BINDING_CONFLICT_CLIPS)
DEMOS.update(PLUGIN_UPDATE_CLIPS)
DEMOS.update(THEME_GUIDE_CLIPS)
DEMOS.update(COMMAND_ERROR_CLIPS)
DEMOS.update(FILE_MENTION_LIMIT_CLIPS)
DEMOS.update(GOTO_NETWORK_CLIPS)
DEMOS.update(MACOS_SETUP_CLIPS)
DEMOS.update(SELECTION_CLIPS)
DEMOS.update(LOCKED_DELETE_CLIPS)
DEMOS.update(SYSTEM_CONTEXT_MENU_CLIPS)
DEMOS.update(TYPING_DELAY_CLIPS)
DEMOS.update(MANUAL_SYNC_CLIPS)
DEMOS.update(DESCRIBE_CHANGES_CLIPS)

def build_themes_script(names):
	"""The themes demo for the installed themes `names`, one still each.

	Only the stills are used: ``fman.json`` gives this demo no video format,
	and ``build_themes.py`` joins the PNGs into the README's GIF. That is why
	the command palette may be on screen between the holds - nothing but the
	``Screenshot`` moments is ever recorded.

	``Command(name)`` types the theme's full name into the quicksearch, which
	matches with ``contains_chars``: a short name is a subsequence of a longer
	one ('Dark' also matches 'Gruvbox Dark'), and ties break by the sorted
	`names` order - which today always puts the exact name first. A future
	theme sorting *before* one whose name it contains ('Ayu Dark' before
	'Dark') would steal the query, so check the stills, not just how many
	were written.

	Length: ~7 s per theme (the name is typed a character at a time) against
	the tool's 300 s cap, i.e. ~40 themes. Its 60 s no-event watchdog is fed
	by the per-theme ``Screenshot``.
	"""
	steps = [
		Pause(1.0),
		# Pin the opacity before the first switch. The recording starts
		# opaque, but a theme may carry an `opacity` of its own, so
		# every switch below could move it. These stills are about color,
		# and a translucent window blends the desktop into the very colors
		# they are meant to show.
		PressKey('Ctrl+Shift+P'), Pause(0.6),
		Command('opacity'), Pause(1.2),
		Command('100'), Pause(1.2),
	]
	for name in names:
		steps += [
			*select_theme_steps(name, THEME_HOLD_S),
			Screenshot(name),
			# The tool saves a still from the next frame it *captures*, so
			# the palette has to stay closed for a moment afterwards.
			Pause(1.2),
		]
	return DemoScript(id=THEMES_DEMO_ID, name='themes', steps=tuple(steps))

def get_script(demo_id, theme_names):
	"""The DemoScript for `demo_id`, or None if there is no such demo."""
	if demo_id == THEMES_DEMO_ID:
		return build_themes_script(theme_names)
	return DEMOS.get(demo_id)

def demo_ids():
	return sorted(set(DEMOS) | {THEMES_DEMO_ID})
