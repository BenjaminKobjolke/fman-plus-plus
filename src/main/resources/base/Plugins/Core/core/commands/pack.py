"""Packing the chosen files into a new archive.

The destination prompt is the transfer one (`get_dest_suggestion`), but the
archive itself is created by the filesystem registered for the suffix the
user typed - so 'x.7z' and 'x.zip' end up handled by different filesystems,
and a suffix nobody registered is refused before any file is read.
"""
from core.commands.archives import _get_handler_for_archive
from core.commands.deletion import _describe
from core.fs import archive_password
from core.path_completion import complete_path
from core.commands.transfer import _from_human_readable, get_dest_suggestion
from core.commands.util import chosen_files, get_opposite_pane
from fman import DirectoryPaneCommand, NO, Task, YES, show_alert, \
	show_input, submit_task
from fman.fs import mkdir, notify_file_changed, prepare_copy, resolve
from fman.url import as_url, dirname, join, splitscheme
# os.path.basename, not fman.url's - see core/commands/transfer.py.
from os.path import basename
from pathlib import PurePath
from functools import partial

import fman.fs
import re

__all__ = ['Pack', 'PackHere', 'PackWithPassword']

# Suggested when the pane's directory has no name of its own ('drives://').
_DEFAULT_ARCHIVE_NAME = 'archive'
_PASSWORD_PACK_ALIAS = 'Pack to archive with password (.zip, .7z)'
_PASSWORD_PACK_PROMPT = 'Pack %s to password-protected (.zip, .7z):'
_PASSWORD_PROMPT = 'Password:'
_CONFIRM_PASSWORD_PROMPT = 'Confirm password:'
_PASSWORD_MISMATCH_MESSAGE = 'The passwords do not match.'
_TAR_PASSWORD_MESSAGE = 'Tar archives cannot be password-protected.'
_DESTINATION_FOLDER_NOT_FOUND_MESSAGE = 'The destination folder does not exist.'
_UNSUPPORTED_DESTINATION_MESSAGE = (
	'Archives can only be created in local or network folders.'
)
_UNSUPPORTED_EXTENSION_MESSAGE = (
	"'%s' is not a supported archive extension. Use .zip, .7z or .tar."
)
_NON_ASCII_ZIP_MESSAGE = (
	'Zip archives do not support non-ASCII passwords in 7-Zip. '
	'Choose a .7z archive instead.'
)

class Pack(DirectoryPaneCommand):

	aliases = ('Pack to archive (.zip, .7z, .tar)',)
	usable_in_viewer = True

	def __call__(self):
		files = chosen_files(self)
		if not files:
			return
		if len(files) == 1:
			dest_name = PurePath(basename(files[0])).stem + '.zip'
		else:
			dest_name = _suggest_archive_name(self.pane.get_path())
		dest_dir = self._get_dest_dir()
		dest_rewritten = self._ask_archive_url(
			files, dest_dir, *get_dest_suggestion(join(dest_dir, dest_name))
		)
		if dest_rewritten:
			password = self._prepare_password(dest_rewritten)
			if password is False:
				return
			try:
				# Create empty archive:
				mkdir(dest_rewritten)
			except FileExistsError:
				answer = show_alert(
					'%s already exists. Do you want to add/update the selected '
					'files?' % basename(dest_rewritten), YES | NO, YES
				)
				if not answer & YES:
					return
			if password is not None:
				archive_password.remember_password(
					splitscheme(dest_rewritten)[1], password
				)
			submit_task(_Pack(files, dest_rewritten))
	def _ask_archive_url(self, files, dest_dir, text, selection_start,
						 selection_end):
		"""The archive's URL under its archive scheme, or None if canceled.

		A refused destination is reported and the prompt reopens with the
		typed text, the wrong part (folder or extension) selected, so it can be
		corrected."""
		get_completions = partial(
			complete_path, dest_dir=dest_dir, src_dir=self.pane.get_path(),
			fs=fman.fs
		)
		while True:
			text = show_input(
				self._get_prompt(files), text, selection_start, selection_end,
				get_completions=get_completions
			)
			if not text:
				return None
			dest = _from_human_readable(text, dest_dir, self.pane.get_path())
			selection_start, selection_end = \
				0, len(text) - len(PurePath(text).name)
			try:
				dest = join(resolve(dirname(dest)), basename(dest))
			except FileNotFoundError:
				show_alert(_DESTINATION_FOLDER_NOT_FOUND_MESSAGE)
				continue
			if splitscheme(dest)[0] != 'file://':
				show_alert(_UNSUPPORTED_DESTINATION_MESSAGE)
				continue
			scheme = _get_handler_for_archive(basename(dest))
			if scheme:
				return scheme + splitscheme(dest)[1]
			suffix = PurePath(text).suffix
			show_alert(_UNSUPPORTED_EXTENSION_MESSAGE % (suffix or basename(dest)))
			selection_start, selection_end = len(text) - len(suffix), len(text)
	def _get_prompt(self, files):
		return 'Pack %s to (.zip, .7z, .tar):' % _describe(files)
	def _get_dest_dir(self):
		return get_opposite_pane(self.pane).get_path()
	def _prepare_password(self, archive_url):
		return None
	def is_visible(self):
		return bool(self.pane.get_file_under_cursor())

class PackHere(Pack):
	aliases = ('Pack here', 'Compress here')
	def _get_dest_dir(self):
		return self.pane.get_path()

class PackWithPassword(Pack):
	aliases = (_PASSWORD_PACK_ALIAS,)
	def _get_prompt(self, files):
		return _PASSWORD_PACK_PROMPT % _describe(files)
	def _prepare_password(self, archive_url):
		file_name = basename(archive_url).lower()
		if file_name.endswith(('.tar', '.tar.gz', '.tar.bz2', '.tar.xz')):
			show_alert(_TAR_PASSWORD_MESSAGE)
			return False
		password = show_input(_PASSWORD_PROMPT, '', password=True)
		if password is None:
			return False
		confirmation = show_input(
			_CONFIRM_PASSWORD_PROMPT, '', password=True
		)
		if confirmation is None:
			return False
		if password != confirmation:
			show_alert(_PASSWORD_MISMATCH_MESSAGE)
			return False
		if file_name.endswith('.zip') and not password.isascii():
			show_alert(_NON_ASCII_ZIP_MESSAGE)
			return False
		return password

def _suggest_archive_name(dir_url):
	scheme, path = splitscheme(dir_url)
	path = path.rstrip('/')
	if scheme == 'file://' and re.fullmatch('[A-Za-z]:', path):
		# A drive root: 'C:.zip' is not a valid file name.
		name = path[0]
	else:
		name = basename(scheme + path)
	return (name or _DEFAULT_ARCHIVE_NAME) + '.zip'

class _Pack(Task):
	def __init__(self, files, archive_url):
		super().__init__('Packing ' + _describe(files), size=len(files) * 100)
		self._files = files
		self._archive = archive_url
	def __call__(self):
		try:
			for f in self._files:
				for task in prepare_copy(f, join(self._archive, basename(f))):
					self.check_canceled()
					self.run(task)
		finally:
			# Archive filesystems notify their scheme; Windows lacks folder watching.
			notify_file_changed(dirname(as_url(splitscheme(self._archive)[1])))
