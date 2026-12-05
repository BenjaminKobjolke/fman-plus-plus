from fman.url import splitscheme, as_human_readable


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
				remove_sources=True
			))
	return tasks
