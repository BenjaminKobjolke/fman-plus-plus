"""
Indexes the files and folders below one folder for the @ file mention popup
(core/commands/file_mention.py), level by level on a background thread.

Level by level - the folder itself, then every subfolder's first level, and
so on - rather than depth-first: the popup shows hits while the walk runs,
and the near ones are what the user is most likely after. MentionSearch
filters new entries on a background thread rather than on the GUI thread. A
depth-first walk would first sink into the first subfolder's whole tree.

No fman import (like quicksearch_matchers.py), so the walk is testable
without Qt. The JustSearch plugin's scanner._scan_dir walks the same way;
neither may import the other, so a fix to one walk likely belongs in both.
"""
from collections import OrderedDict, deque, namedtuple
from os.path import join
from threading import Event, Lock, Thread
from time import monotonic, time

import os

from core.file_index_db import FileIndexOptions

IndexEntry = namedtuple('IndexEntry', ('path', 'rel_path', 'is_dir'))

# Default for the Core setting file_index_max_entries.
MAX_ENTRIES = 1_000_000
REFRESH_INTERVAL_SECONDS = 0.15
_pruned = False
_prune_lock = Lock()

class FileMentionIndex:
	def __init__(self, root_path, excluded, db=None, options=None, max_entries=None):
		# `excluded`: lower-case folder names that are neither listed nor
		# entered.
		self._root = root_path
		self._excluded = excluded
		self._db = db
		self._options = options or FileIndexOptions('background', 300, 30)
		self._max_entries = max_entries or MAX_ENTRIES
		self._entries = []
		self._groups = OrderedDict()
		self._version = 0
		self._lock = Lock()
		self._truncated = False
		self._stop = Event()
		self._done = False
		self._checking = False
		self._published = {}
		self._refresh = None
		self._last_refresh = 0
	def start(self):
		Thread(target=self._run, daemon=True).start()
	def stop(self):
		self._stop.set()
	def set_refresh(self, fn):
		self._refresh = fn
	def snapshot(self):
		with self._lock:
			return list(self._entries)
	def count(self):
		with self._lock:
			return len(self._entries)
	@property
	def truncated(self):
		with self._lock:
			return self._truncated
	@property
	def done(self):
		return self._done
	@property
	def version(self):
		with self._lock:
			return self._version
	def _run(self):
		self._checking = self._db is not None and self._options.validate == 'background'
		try:
			if self._checking:
				self._publish_stored_entries()
			self._walk()
		finally:
			self._checking = False
			self._done = True
			self._notify(force=True)
	@property
	def checking(self):
		return self._checking
	def _publish_stored_entries(self):
		folders = deque([(self._root, '')])
		while folders:
			folder, rel_folder = folders.popleft()
			stored = self._db.get_folder(folder)
			if stored is None:
				continue
			entries = [
				(name, is_dir) for name, is_dir in stored.entries
				if not (is_dir and name.lower() in self._excluded)
			]
			items = [
				IndexEntry(join(folder, name), join(rel_folder, name), is_dir)
				for name, is_dir in entries
			]
			self._append_group(rel_folder, items)
			self._published[folder] = (rel_folder, entries)
			folders.extend(
				(join(folder, name), join(rel_folder, name))
				for name, is_dir in entries if is_dir
			)
	def _walk(self):
		folders = deque([(self._root, '')])
		used_folders = []
		visited_folders = set()
		last_commit = monotonic()
		completed = False
		try:
			while folders:
				folder, rel_folder = folders.popleft()
				entries = self._list_folder(folder)
				if self._db is not None:
					used_folders.append(folder)
				visited_folders.add(folder)
				subfolders = self._index_folder(folder, rel_folder, entries)
				if subfolders is None:
					return
				folders.extend(subfolders)
				if self._flush_due(used_folders, last_commit):
					self._touch_used(used_folders)
					used_folders = []
					self._db.commit()
					last_commit = monotonic()
			completed = True
		finally:
			if self._db is not None:
				self._touch_used(used_folders)
				self._db.commit()
		if completed and self._db is not None:
			self._clear_unvisited(visited_folders)
			self._prune_once()
	def _index_folder(self, folder, rel_folder, entries):
		# Returns the subfolders to walk next, or None when the walk must end.
		if entries is None:
			published = self._published.get(folder)
			if published is not None:
				self.replace_folder(published[0], [])
			return []
		kept_entries = self._kept_entries(entries)
		if kept_entries is None:
			return None
		self._publish_folder(folder, rel_folder, kept_entries)
		if self._stop.is_set():
			return None
		if self.count() >= self._max_entries:
			with self._lock:
				self._truncated = True
			return None
		self._notify()
		return [
			(join(folder, name), join(rel_folder, name))
			for name, is_dir in kept_entries if is_dir
		]
	def _kept_entries(self, entries):
		# None when the walk was stopped while filtering.
		kept_entries = []
		for name, is_dir in entries:
			if self._stop.is_set():
				return None
			if is_dir and name.lower() in self._excluded:
				continue
			kept_entries.append((name, is_dir))
		return kept_entries
	def _publish_folder(self, folder, rel_folder, kept_entries):
		published = self._published.get(folder)
		if published is None:
			self._add_folder(folder, rel_folder, kept_entries)
		elif published[1] != kept_entries:
			self.replace_folder(rel_folder, [
				IndexEntry(join(folder, name), join(rel_folder, name), is_dir)
				for name, is_dir in kept_entries
			])
	def _clear_unvisited(self, visited_folders):
		for folder, (rel_folder, _) in self._published.items():
			if folder not in visited_folders:
				self.replace_folder(rel_folder, [])
	def _list_folder(self, folder):
		if self._db is None:
			return self._scan_folder(folder)
		db = self._db
		stored = db.get_folder(folder)
		now = getattr(db, '_clock', time)()
		if stored is not None and now - stored.checked_at < self._options.check_seconds:
			return list(stored.entries)
		try:
			mtime_ns = os.stat(folder).st_mtime_ns
		except OSError:
			db.delete_folder(folder)
			return None
		if stored is not None and mtime_ns == stored.mtime_ns:
			db.touch_checked(folder, now)
			return list(stored.entries)
		entries = self._scan_folder(folder)
		if entries is None:
			db.delete_folder(folder)
			return None
		if stored is not None:
			new_dirs = {name for name, is_dir in entries if is_dir}
			for name, is_dir in stored.entries:
				if is_dir and name not in new_dirs:
					db.delete_folder(join(folder, name))
		db.put_listing(folder, mtime_ns, entries, now)
		return entries
	def _scan_folder(self, folder):
		try:
			with os.scandir(folder) as listing:
				entries = []
				for entry in listing:
					try:
						is_dir = entry.is_dir(follow_symlinks=False)
					except OSError:
						continue
					entries.append((entry.name, is_dir))
			return entries
		except OSError:
			return None
	def _flush_due(self, used_folders, last_commit):
		return self._db is not None and (
			len(used_folders) >= 50 or monotonic() - last_commit >= 0.5
		)
	def _touch_used(self, folders):
		if folders:
			self._db.touch_used(folders, getattr(self._db, '_clock', time)())
	def _prune_once(self):
		global _pruned
		max_age_days = self._options.max_age_days if self._options is not None else 0
		if max_age_days <= 0 or _pruned:
			return
		with _prune_lock:
			if not _pruned:
				now = getattr(self._db, '_clock', time)()
				self._db.prune(now - max_age_days * 86400)
				self._db.commit()
				_pruned = True
	def _add_folder(self, folder, rel_folder, entries):
		# `entries`: unfiltered (name, is_dir) pairs for `folder`.
		self._append_group(rel_folder, [
			IndexEntry(join(folder, name), join(rel_folder, name), is_dir)
			for name, is_dir in entries
		])
	def _append_group(self, rel_folder, items):
		with self._lock:
			items = list(items)
			self._groups[rel_folder] = items
			room = max(0, self._max_entries - len(self._entries))
			self._entries.extend(items[:room])
			if len(items) > room:
				self._truncated = True
	def replace_folder(self, rel_folder, items):
		with self._lock:
			self._groups[rel_folder] = list(items)
			self._entries = []
			for group in self._groups.values():
				room = max(0, self._max_entries - len(self._entries))
				self._entries.extend(group[:room])
				if len(self._entries) >= self._max_entries:
					break
			self._truncated = len(self._entries) >= self._max_entries
			self._version += 1
	def _notify(self, force=False):
		now = monotonic()
		if not force and now - self._last_refresh < REFRESH_INTERVAL_SECONDS:
			return
		self._last_refresh = now
		if self._refresh is not None:
			self._refresh()
