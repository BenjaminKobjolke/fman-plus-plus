"""Handing a directory - or a preview of a file - to another program.

The native file manager also supports network:// locations on Windows. A
terminal and Quick Look still need file:// paths on disk.
"""
from core.quicksearch_matchers import contains_chars_after_separator, \
	contains_chars, matched_in_order
from core.commands.util import chosen_files, is_file_url
from core.os_ import open_native_file_manager, open_terminal_in_directory
from core.settings import SETTINGS_FILE, get_setting, save_setting
from core.terminals import AUTO, installed_presets
from fman import ApplicationCommand, DirectoryPaneCommand, PLATFORM, \
	QuicksearchItem, show_alert, show_quicksearch, show_status_message
from fman.fs import iterdir
from fman.url import as_human_readable, join, splitscheme
from subprocess import Popen, DEVNULL

__all__ = [
	'CompareDirectories', 'OpenNativeFileManager', 'OpenTerminal'
]
if PLATFORM == 'Windows':
	__all__.append('SelectTerminal')
if PLATFORM == 'Mac':
	__all__.append('QuickLook')

class OpenTerminal(DirectoryPaneCommand):

	aliases = ('Terminal',)
	usable_in_viewer = True

	def __call__(self):
		scheme, path = splitscheme(self.pane.get_path())
		if scheme != 'file://':
			show_alert(
				"Can currently open the terminal only in local directories."
			)
			return
		open_terminal_in_directory(path)

if PLATFORM == 'Windows':
	class SelectTerminal(ApplicationCommand):

		aliases = ('Select terminal',)

		def __call__(self) -> None:
			presets = installed_presets()
			current = get_setting(SETTINGS_FILE, 'terminal', AUTO)
			entries = [(AUTO, 'Auto')]
			entries.extend((settings, name) for name, _exe, settings in presets)
			current_index = next(
				(index for index, (value, _label) in enumerate(entries)
				 if value == current),
				0,
			)
			matchers = (contains_chars_after_separator(' '), contains_chars)
			result = show_quicksearch(
				lambda query: matched_in_order(
					matchers, [(label, value) for value, label in entries], query,
					lambda value, label, highlight: QuicksearchItem(
						value, label, highlight,
						hint='current' if value == current else '',
					),
				),
				item=current_index,
			)
			if not result or result[1] == current:
				return
			value = result[1]
			save_setting(SETTINGS_FILE, 'terminal', value)
			name = next(label for entry, label in entries if entry == value)
			show_status_message('Terminal: ' + name, timeout_secs=3)

class OpenNativeFileManager(DirectoryPaneCommand):
	usable_in_viewer = True

	def __call__(self):
		url = self.pane.get_path()
		scheme, path = splitscheme(url)
		if scheme == 'file://':
			location = as_human_readable(url)
		elif scheme == 'network://':
			# win32wnet is Windows-only, and network:// only exists there.
			from core.fs.local.windows.network import native_location
			location = native_location(path)
		else:
			if PLATFORM == 'Mac':
				native_fm = 'Finder'
			elif PLATFORM == 'Windows':
				native_fm = 'Explorer'
			else:
				native_fm = 'your native file manager'
			show_alert("Cannot open %s in %s" % (native_fm, scheme))
			return
		open_native_file_manager(location)

class CompareDirectories(DirectoryPaneCommand):
	def __call__(self):
		this = self.pane
		panes = this.window.get_panes()
		this_index = panes.index(this)
		other_index = (this_index + 1) % len(panes)
		left = panes[min(this_index, other_index)]
		right = panes[max(this_index, other_index)]
		res_left = self._select_nonexistent_in_other(left, right)
		res_right = self._select_nonexistent_in_other(right, left)
		if res_left == res_right == 0:
			message = 'The directories contain the same file <em>names</em>.' \
			          '<br/>(Did not compare contents, Size or Modified.)'
		else:
			msg_parts = []
			def report(count, this_side, other_side):
				if count:
					msg_parts.append(
						'The %s pane contains %d file%s not present on the %s.'
						% (this_side, count, '' if count == 1 else 's', other_side)
					)
			report(res_left, 'left', 'right')
			report(res_right, 'right', 'left')
			message = '<br/>'.join(msg_parts)
		show_alert(message)
	def _select_nonexistent_in_other(self, this, other):
		this.clear_selection()
		other_files = set(iterdir(other.get_path()))
		url = this.get_path()
		nonexistent = set(f for f in iterdir(url) if f not in other_files)
		this.select(join(url, f) for f in nonexistent)
		return len(nonexistent)

if PLATFORM == 'Mac':
	class QuickLook(DirectoryPaneCommand):

		aliases = ('Quick Look',)

		def __call__(self):
			files = chosen_files(self)
			if not files:
				return
			if any(not is_file_url(f) for f in files):
				show_alert('Sorry, can only preview normal files.')
				return
			args = ['qlmanage', '-p']
			args.extend(map(as_human_readable, files))
			Popen(args, stdout=DEVNULL, stderr=DEVNULL)
