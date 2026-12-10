"""
"New theme from current" saves the colors you see now as your own theme and
"Edit theme" opens the active theme's file; both switch to the theme and
open its file in the configured editor. Saving the file recolors fman at
once - the engine watches it (fman.impl.theme_watcher). Writing and checking
theme files lives in fman.impl.theme_files. See docs/functions/edit-theme.md.
"""
from core.panes import reload_panes
from fman import ApplicationCommand, create_theme, get_editable_theme_file, \
	get_theme, has_theme_overrides, set_theme, show_alert, show_input, \
	show_status_message
from fman.url import as_url

__all__ = ['EditTheme', 'NewThemeFromCurrent']

NAME_PROMPT = 'Name of the new theme:'
DEFAULT_NAME_SUFFIX = ' copy'
OPENED_MESSAGE = "Editing theme '%s'. Saving the file recolors fman."
OVERRIDE_NOTE = \
	'Your own opacity, icon, font or background settings still win over it.'
WRITE_FAILED = 'Could not write the theme file: %s'
_MESSAGE_SECS = 8

def default_theme_name(current):
	return current + DEFAULT_NAME_SUFFIX

def opened_message(name, has_overrides):
	result = OPENED_MESSAGE % name
	return result + ' ' + OVERRIDE_NOTE if has_overrides else result

def _open_theme(window, name, path):
	# set_theme also points the live reload at the file just written.
	set_theme(name)
	reload_panes(window)
	window.get_panes()[0].run_command('open_with_editor', {'url': as_url(path)})
	show_status_message(
		opened_message(name, has_theme_overrides()), _MESSAGE_SECS
	)

class NewThemeFromCurrent(ApplicationCommand):

	aliases = ('New theme from current',)

	def __call__(self):
		default = default_theme_name(get_theme())
		# Selected, so typing replaces the suggestion.
		name = show_input(NAME_PROMPT, default, selection_end=len(default))
		if name is None:
			return
		name = name.strip()
		try:
			path = create_theme(name)
		except ValueError as e:
			show_alert(str(e))
			return
		except OSError as e:
			show_alert(WRITE_FAILED % e)
			return
		_open_theme(self.window, name, path)

class EditTheme(ApplicationCommand):

	aliases = ('Edit theme',)

	def __call__(self):
		try:
			path = get_editable_theme_file()
		except OSError as e:
			show_alert(WRITE_FAILED % e)
			return
		_open_theme(self.window, get_theme(), path)
