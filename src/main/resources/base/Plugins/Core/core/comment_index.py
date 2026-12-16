"""
Indexes the commented files and folders below one folder for Find by comment
(core/commands/find_by_tag.py).

Walks like the @ file mention index - level by level, same exclusions and
cap - but keeps only the entries whose descript.ion comment is set, with
that comment, so the popup can match the query against comment text.
"""
from collections import namedtuple
from core.descript_ion import DESCRIPT_ION, comments_in
from core.file_mention_index import FileMentionIndex
from os.path import join

CommentEntry = namedtuple(
	'CommentEntry', ('path', 'rel_path', 'is_dir', 'comment')
)

class CommentIndex(FileMentionIndex):
	def _add_folder(self, folder, rel_folder, entries):
		names = [name for name, _ in entries]
		# Most folders have no descript.ion; skip them without opening it.
		if DESCRIPT_ION not in (name.lower() for name in names):
			return
		try:
			comments = comments_in(folder, names)
		except (OSError, ValueError):
			# Unreadable or undecodable: skip it, as the walk skips folders
			# it cannot list.
			return
		self._append_group(rel_folder, [
			CommentEntry(
				join(folder, name), join(rel_folder, name), is_dir,
				comments[name]
			)
			for name, is_dir in entries if name in comments
		])
