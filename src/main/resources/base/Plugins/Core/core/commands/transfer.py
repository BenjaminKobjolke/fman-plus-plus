"""Moving files somewhere else: copy, move, symlink, drag-and-drop.

All of them ask the same question first - "to where?" - so they share
`_TreeCommand`, which resolves the answer (relative paths, existing
directories, overwriting a single file) before any file is touched.
Packing asks it too, through `get_dest_suggestion` - see
core/commands/pack.py.
"""
# `import *` skips underscore names: get_dest_suggestion splits the extension
# off the name it suggests, the same way the editor's "New file" prompt does.
from core import elevation
from core.commands.new_file import _find_extension_start, get_dest_suggestion
from core.commands.util import get_opposite_pane, \
	CANNOT_READ, NO_SELECTION
from core.commands.deselect_after_transfer import is_enabled as \
	deselect_after_transfer_enabled
from core.commands.confirmations import CONFIRM_COPY, CONFIRM_MOVE, \
	is_confirm_enabled, skip_prompt_destination
from core.fileoperations import CopyFiles, MoveFiles
from core.path_completion import complete_path
from core.transfer_queue import run_queued
from core.util import is_parent
from core.undo_history import CopyRecord, MoveRecord, record_transfer
from core.commands import show_file_comment_error
from core.descript_ion import copy_comments, move_comments
from fman import DirectoryPaneCommand, DirectoryPaneListener, NO, YES, \
	submit_task
from fman.fs import makedirs
from fman.url import as_human_readable, join, splitscheme
from fman.impl.transfer_summary import STATUS_TIMEOUT, TransferSummary, TransferVerb
# os.path.basename, not fman.url's: this is what core/commands/__init__.py
# used before this module existed (its later `from os.path import basename`
# shadowed the URL one for the whole file).
from os.path import basename
from pathlib import PurePath
from functools import partial
from typing import TYPE_CHECKING

import fman
import fman.fs
import re

__all__ = ['Copy', 'DragAndDropListener', 'Move', 'Symlink',
           'get_dest_suggestion']

if TYPE_CHECKING:
	from core.commands.symlink import Symlink

def __getattr__(name):
	if name == 'Symlink':
		from core.commands.symlink import Symlink
		return Symlink
	raise AttributeError(name)

class _TreeCommand(DirectoryPaneCommand):
	# Copy, Move and Symlink all operate on the viewed file.
	usable_in_viewer = True
	_files_from_selection = False
	_queued = True
	_confirm_setting = None

	def __call__(self, files=None, dest_dir=None):
		self._files_from_selection = files is None
		if files is None:
			files = self.get_chosen_files()
		if dest_dir is None:
			dest_dir = get_opposite_pane(self.pane).get_path()
		if self._confirm_setting and not is_confirm_enabled(self._confirm_setting):
			proceed = skip_prompt_destination(type(self), files, dest_dir)
		else:
			proceed = self._confirm_tree_operation(files, dest_dir)
		if proceed:
			dest_dir, dest_name = proceed
			transfers = tuple(
				(file_, join(dest_dir, dest_name or basename(file_)))
				for file_ in files
			)
			if self._queued:
				run_queued(
					self._queue_title(transfers),
					partial(self._run, files, dest_dir, dest_name, transfers)
				)
			else:
				self._run(files, dest_dir, dest_name, transfers)
	def _run(self, files, dest_dir, dest_name, transfers):
		self._transfer_summary = self._new_transfer_summary(files, dest_dir)
		# Check destination state when this operation reaches the queue head.
		destinations_that_existed = {
			dest_url for _, dest_url in transfers
			if fman.fs.exists(dest_url)
		}
		operation = None
		elevated = self._call_elevated(files, dest_dir, dest_name)
		if elevated and self._transfer_summary:
			self._transfer_summary.mark_incomplete()
		if not elevated:
			if not fman.fs.exists(dest_dir):
				makedirs(dest_dir, exist_ok=True)
			operation = self._call(files, dest_dir, dest_name)
		if self._transfer_summary:
			if operation is None:
				self._transfer_summary.mark_incomplete()
			message = self._transfer_summary.finish()
			if message:
				fman.show_status_message(message, timeout_secs=STATUS_TIMEOUT)
		if operation is not None:
			transfers = tuple(
				(src, operation.renamed_dests.get(dest, dest))
				for src, dest in transfers
			)
		self._record_operation(transfers, destinations_that_existed)
	@classmethod
	def _queue_title(cls, transfers):
		verb = cls._verb().capitalize()
		if len(transfers) == 1:
			_, dest_url = transfers[0]
			dest_dir, dest_name = _split(dest_url)
			return '%s "%s" to %s' % (
				verb, dest_name, as_human_readable(dest_dir)
			)
		return '%s %d files to %s' % (
			verb, len(transfers),
			as_human_readable(_split(transfers[0][1])[0])
		)
	def _record_operation(self, transfers, destinations_that_existed):
		pass
	def _new_transfer_summary(self, files, dest_dir):
		return None
	def _call(self, files, dest_dir, dest_name=None):
		raise NotImplementedError()
	def _call_elevated(self, files, dest_dir, dest_name):
		# Returns whether core.elevation took care of it - see there.
		return False
	@classmethod
	def _confirm_tree_operation(cls, files, dest_dir, ui=fman, fs=fman.fs):
		if not files:
			ui.show_alert(NO_SELECTION)
			return
		dest_path = as_human_readable(dest_dir)
		verb = cls._verb().capitalize()
		selection_end = None # Select everything
		exists_and_is_dir = False
		if len(files) == 1:
			file_, = files
			dest_name = cls._suggest_name(file_)
			try:
				exists_and_is_dir = fs.is_dir(file_)
			except FileNotFoundError:
				exists_and_is_dir = False
			except OSError as e:
				ui.show_alert(CANNOT_READ % (as_human_readable(file_), e))
				return
			if not exists_and_is_dir:
				selection_end = _find_extension_start(dest_name)
			message = '%s "%s" to\n%s' % (verb, dest_name, dest_path)
			suggested_dst = dest_name
		else:
			message = '%s %d files to' % (verb, len(files))
			suggested_dst = dest_path
		dest = ui.show_input(
			message, suggested_dst, 0, selection_end,
			get_completions=partial(
				complete_path, dest_dir=dest_dir, src_dir=None, fs=fs
			)
		)
		if dest:
			dest_url = _from_human_readable(dest, dest_dir, None)
			if fs.exists(dest_url):
				try:
					dest_is_dir = fs.is_dir(dest_url)
				except OSError as e:
					ui.show_alert(CANNOT_READ % (dest, e))
					return
				if dest_is_dir:
					if len(files) == 1 and fs.samefile(dest_url, files[0]):
						# This happens when renaming a/ -> A/ on
						# case-insensitive file systems.
						return _split(dest_url)
					if cls._is_into_itself(files, dest_url, ui, fs):
						return
					if exists_and_is_dir and \
						dest_url == join(dest_dir, dest_name):
						# The dir's own name, left as suggested: merge into
						# the existing dir of that name. Returning dest_url
						# would nest a second copy inside it.
						return dest_dir, None
					return dest_url, None
				else:
					if len(files) == 1:
						return _split(dest_url)
					else:
						ui.show_alert(
							'You cannot %s multiple files to a single file!' %
							cls._verb()
						)
			else:
				if len(files) == 1:
					if cls._is_into_itself(files, dest_url, ui, fs):
						return
					return _split(dest_url)
				else:
					choice = ui.show_alert(
						'%s does not exist. Do you want to create it '
						'as a directory and %s the files there?' %
						(as_human_readable(dest_url), cls._verb()),
						YES | NO, YES
					)
					if choice & YES:
						return dest_url, None
	@classmethod
	def _suggest_name(cls, file_url):
		return basename(file_url)
	@classmethod
	def _is_into_itself(cls, files, dest_url, ui, fs):
		for file_ in files:
			if is_parent(file_, dest_url, fs):
				ui.show_alert('You cannot %s a file to itself!' % cls._verb())
				return True
		return False
	@classmethod
	def _verb(cls):
		return cls.__name__.lower()
	def is_visible(self):
		return bool(self.pane.get_file_under_cursor())

def _from_human_readable(path_or_url, dest_dir, src_dir):
	try:
		splitscheme(path_or_url)
	except ValueError:
		dest_scheme, dest_dir_path = splitscheme(dest_dir)
		if src_dir:
			# Treat dest as relative to src_dir:
			base_path = splitscheme(src_dir)[1]
		else:
			base_path = dest_dir_path
		if base_path.endswith(':'):
			# A drive root is 'C:' here. PurePath('C:', 'a') is 'C:a' - relative
			# to the drive's current directory, not to its root.
			base_path += '/'
		path_or_url = dest_scheme + PurePath(base_path, path_or_url).as_posix()
	return path_or_url

def _split(url):
	scheme, tail = splitscheme(url)
	head, tail = re.match('(/*)(.*?)$', tail).groups()
	if '/' in tail:
		h2, tail = tail.rsplit('/', 1)
		head += h2
	return scheme + head, tail

class Copy(_TreeCommand):
	_confirm_setting = CONFIRM_COPY
	_archive_schemes = {'zip://', '7z://', 'tar://', 'rar://', 'ctar://'}

	def _new_transfer_summary(self, files, dest_dir):
		dest_scheme = splitscheme(dest_dir)[0]
		source_schemes = {splitscheme(file_)[0] for file_ in files}
		verb = (
			TransferVerb.EXTRACT
			if dest_scheme == 'file://' and source_schemes and
			source_schemes <= self._archive_schemes
			else TransferVerb.COPY
		)
		return TransferSummary(verb)

	def _call(self, files, dest_dir, dest_name=None):
		on_files_done = self._deselect if \
			self._files_from_selection and deselect_after_transfer_enabled() \
			else None
		operation = CopyFiles(
			files, dest_dir, dest_name, on_files_done=on_files_done,
			summary=getattr(self, '_transfer_summary', None)
		)
		submit_task(operation)
		return operation
	def _deselect(self, urls):
		self.pane.deselect(urls)
	def _call_elevated(self, files, dest_dir, dest_name):
		return elevation.copy(files, dest_dir, dest_name)
	def _record_operation(self, transfers, destinations_that_existed):
		successful = record_transfer(
			CopyRecord, transfers, destinations_that_existed, fman.fs.exists
		)
		if successful:
			try:
				copy_comments(successful)
			except OSError as error:
				show_file_comment_error(error)

class Move(_TreeCommand):
	_confirm_setting = CONFIRM_MOVE

	def _new_transfer_summary(self, files, dest_dir):
		return TransferSummary(TransferVerb.MOVE)

	def _call(self, files, dest_dir, dest_name=None):
		operation = MoveFiles(
			files, dest_dir, dest_name,
			summary=getattr(self, '_transfer_summary', None)
		)
		submit_task(operation)
		return operation
	def _call_elevated(self, files, dest_dir, dest_name):
		return elevation.move(files, dest_dir, dest_name)
	def _record_operation(self, transfers, destinations_that_existed):
		successful = record_transfer(
			MoveRecord, transfers, destinations_that_existed, fman.fs.exists
		)
		successful = tuple(
			(src, dst) for src, dst in successful
			if not fman.fs.exists(src)
		)
		if successful:
			try:
				move_comments(successful)
			except OSError as error:
				show_file_comment_error(error)

def drop_command(file_urls, dest_dir, is_copy_not_move):
	schemes = set(splitscheme(url)[0] for url in file_urls)
	src_scheme = next(iter(schemes)) if len(schemes) == 1 else ''
	dest_scheme = splitscheme(dest_dir)[0]
	if src_scheme != dest_scheme:
		# The default value for `is_copy_not_move` is False. But consider
		# the case where the user drags a file from a Zip archive to the
		# local file system. In this case, `is_copy_not_move` might indicate
		# "move" simply because it's the default. But most likely, the user
		# simply wants to extract the file and not also remove it from the
		# Zip file. Respect this:
		is_copy_not_move = True
	return 'copy' if is_copy_not_move else 'move'

class DragAndDropListener(DirectoryPaneListener):
	def on_files_dropped(self, file_urls, dest_dir, is_copy_not_move):
		command = drop_command(file_urls, dest_dir, is_copy_not_move)
		self.pane.run_command(
			command, {'files': file_urls, 'dest_dir': dest_dir}
		)
		return True
