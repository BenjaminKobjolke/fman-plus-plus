"""Turn a destination typed by the user into a URL, and split URLs."""
from fman.url import splitscheme
from pathlib import PurePath

import re

__all__ = []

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
