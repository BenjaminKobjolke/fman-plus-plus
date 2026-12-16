"""Browse and manage bundled themes and the user's theme files."""
from core.commands.theme import _MATCHERS, CURRENT_HINT
from core.commands.theme_edit import open_theme
from core.panes import reload_panes
from core.quicksearch_matchers import matched_in_order
from core import trash
from enum import Enum
from fman import ApplicationCommand, QuicksearchItem, get_editable_theme_file, \
	get_theme, get_theme_files, NO, set_theme, show_alert, \
	show_quicksearch, YES
from fman.impl.themes import DEFAULT_THEME

__all__ = ['ManageThemes']

_HINT_USER_OVERRIDE = 'yours, overrides bundled'
_HINT_USER_ONLY = 'yours'
_HINT_BUNDLED = 'bundled'
_HINT_BUILT_IN = 'built-in'
_LABELS = {
	'apply': 'Apply',
	'edit': 'Edit',
	'revert': 'Revert to bundled',
	'delete': 'Delete',
}
_REVERT_PROMPT = \
	"Move your '%s' to the Recycle Bin and use the bundled theme again?"
_DELETE_PROMPT = "Move theme '%s' to the Recycle Bin?"
_TRASH_FAILED = 'Could not move the theme file to the Recycle Bin: %s'

class ThemeAction(Enum):
	APPLY = 'apply'
	EDIT = 'edit'
	REVERT = 'revert'
	DELETE = 'delete'

def theme_hint(info, current):
	if info.user_file:
		result = _HINT_USER_OVERRIDE if info.bundled else _HINT_USER_ONLY
	else:
		result = _HINT_BUNDLED if info.bundled else _HINT_BUILT_IN
	return result + (', ' + CURRENT_HINT if info.name == current else '')

def theme_actions(info, current):
	result = [] if info.name == current else [ThemeAction.APPLY]
	result.append(ThemeAction.EDIT)
	if info.user_file and info.bundled:
		result.append(ThemeAction.REVERT)
	elif info.user_file:
		result.append(ThemeAction.DELETE)
	return result

def get_manager_items(infos, current, query):
	return matched_in_order(
		_MATCHERS, [(info.name, info) for info in infos], query,
		lambda info, name, highlight: QuicksearchItem(
			info, name, highlight, theme_hint(info, current)
		)
	)

def _action_items(actions):
	return [
		QuicksearchItem(action, _LABELS[action.value])
		for action in actions
	]

class ManageThemes(ApplicationCommand):

	aliases = ('Manage themes',)

	def __call__(self):
		selected_name = get_theme()
		selected_index = 0
		while True:
			infos = get_theme_files()
			current = get_theme()
			names = [info.name for info in infos]
			if selected_name in names:
				selected_index = names.index(selected_name)
			else:
				selected_index = min(selected_index, len(names) - 1)
			selected = show_quicksearch(
				lambda query: get_manager_items(infos, current, query),
				item=selected_index
			)
			if not selected:
				return
			_, info = selected
			selected_index = names.index(info.name)
			selected_name = info.name
			action = show_quicksearch(
				lambda query: _action_items(theme_actions(info, current))
			)
			if action and self._run(action[1], info, current):
				return

	def _run(self, action, info, current):
		"""Run `action` on `info`; True when the manager should close."""
		if action is ThemeAction.APPLY:
			set_theme(info.name)
			reload_panes(self.window)
			return True
		if action is ThemeAction.EDIT:
			try:
				path = get_editable_theme_file(info.name)
				open_theme(self.window, info.name, path)
			except OSError as e:
				show_alert('Could not write the theme file: %s' % e)
			return True
		if action in (ThemeAction.REVERT, ThemeAction.DELETE):
			self._trash(info, current, action is ThemeAction.REVERT)
		return False

	def _trash(self, info, current, is_revert):
		prompt = _REVERT_PROMPT if is_revert else _DELETE_PROMPT
		if not (show_alert(prompt % info.name, YES | NO, NO) & YES):
			return
		try:
			trash.move_to_trash(info.user_file)
		except OSError as e:
			show_alert(_TRASH_FAILED % e)
			return
		if info.name == current:
			set_theme(info.name if is_revert else DEFAULT_THEME)
			reload_panes(self.window)
