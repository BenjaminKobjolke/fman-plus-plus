from contextlib import contextmanager
from core.color_label_results import MoveKind, MoveResult
from core.fs.local import read_only
from fman.url import splitscheme, as_human_readable, as_os_path, as_url
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

import os


@contextmanager
def extracted_moves(fman_fs, remove_sources, confirmed: list[MoveResult]):
	"""Moves 7-Zip's output into place; each destination folder is told once.

	fman.fs.move(...) notifies per file and waits for the pane to show it:
	about 30 files a second, minutes for a large selection. For a Move,
	`remove_sources(paths_in_zip)` then deletes the entries that arrived.
	"""
	parents = set()
	moved: list[tuple[str, MoveResult]] = []
	def move(src_ospath, dst_ospath, path_in_zip, source_url):
		# Native path: adds the extended-length prefix for long Windows paths.
		destination_url = as_url(dst_ospath)
		dst = as_os_path(destination_url)
		replaced = remove_sources and os.path.lexists(dst)
		with read_only.writable_destination(dst):
			os.replace(src_ospath, dst)
		parents.add(os.path.dirname(dst_ospath))
		if remove_sources:
			if not os.path.exists(dst):
				raise OSError(
					'Copy completed but the destination is missing; '
					'the source was kept.'
				)
			kind = MoveKind.REPLACE_FILE if replaced else MoveKind.ITEM
			moved.append((path_in_zip, MoveResult(source_url, destination_url, kind)))
	try:
		yield move
	finally:
		# Also after a failure or Cancel: what moved so far leaves the archive
		# (no duplicates) and shows in the pane.
		try:
			if moved:
				remove_sources([path for path, _result in moved])
				confirmed.extend(result for _path, result in moved)
		finally:
			for parent in parents:
				fman_fs.notify_file_changed(as_url(parent))


def delete_from_archive(filesystem, zip_path, paths_in_zip):
	"""One 7-Zip run for all entries; one 7-Zip per entry rewrites the archive
	each time."""
	from core.fs.zip import _run_7zip # Imported late: core.fs.zip imports this.
	with TemporaryDirectory() as tmp_dir:
		list_file = Path(tmp_dir, 'paths.txt')
		list_file.write_text('\n'.join(paths_in_zip) + '\n', encoding='utf-8')
		with filesystem._preserve_empty_parent(zip_path, paths_in_zip[0]):
			_run_7zip(['d', zip_path, '@' + str(list_file), '-scsUTF-8'])
	parents = set()
	for path in paths_in_zip:
		filesystem.cache.clear(zip_path + '/' + path)
		parent = str(PurePosixPath(path).parent)
		parents.add(zip_path if parent == '.' else zip_path + '/' + parent)
	# A reload per archive folder instead of a blocking pane update per entry:
	for parent in parents:
		filesystem.notify_file_changed(parent)


def prepare_copy_batch(filesystem, transfers, extract, extract_batch, fallback):
	transfers = list(transfers)
	groups = {}
	for src_url, dst_url in transfers:
		src_scheme, src_path = splitscheme(src_url)
		dst_scheme, _dst_path = splitscheme(dst_url)
		if src_scheme != filesystem.scheme or dst_scheme != 'file://':
			return fallback(transfers)
		zip_path, path_in_zip = filesystem._split(src_path)
		groups.setdefault(zip_path, []).append((
			path_in_zip, as_human_readable(dst_url), src_url
		))
	tasks = []
	for zip_path, paths in groups.items():
		if len(paths) == 1:
			path_in_zip, dst_ospath, src_url = paths[0]
			task = extract(
				filesystem._fs, filesystem._7zip_archive(zip_path),
				path_in_zip, dst_ospath
			)
			task.transfer_sources = [src_url]
			tasks.append(task)
		else:
			tasks.append(extract_batch(
				filesystem._fs, filesystem._7zip_archive(zip_path), paths
			))
	return tasks


def prepare_move_batch(filesystem, transfers, extract_batch, fallback):
	transfers = list(transfers)
	groups = {}
	for src_url, dst_url in transfers:
		src_scheme, src_path = splitscheme(src_url)
		dst_scheme, _dst_path = splitscheme(dst_url)
		if src_scheme != filesystem.scheme or dst_scheme != 'file://':
			return fallback(transfers)
		zip_path, path_in_zip = filesystem._split(src_path)
		groups.setdefault(zip_path, []).append((
			path_in_zip, as_human_readable(dst_url), src_url, dst_url
		))
	tasks = []
	for zip_path, paths in groups.items():
		if len(paths) == 1:
			_src_path, _dst_path, src_url, dst_url = paths[0]
			tasks.extend(filesystem.prepare_move(src_url, dst_url))
		else:
			tasks.append(extract_batch(
				filesystem._fs, filesystem._7zip_archive(zip_path),
				[(path, dst, src) for path, dst, src, _dst_url in paths],
				remove_sources=lambda moved, zip_path=zip_path:
					delete_from_archive(filesystem, zip_path, moved)
			))
	return tasks
