"""Go To rows for environment variables that point to folders (%TEMP%, ...)."""

from core.quicksearch_matchers import contains_substring, matched_in_order, \
	path_starts_with
from fman import QuicksearchItem
from os.path import isabs, normpath
from typing import Callable, Mapping

import os

_MATCHERS = (path_starts_with, contains_substring)

class EnvVarSuggestions:
	def __init__(
		self, environ: Mapping[str, str] = os.environ,
		isdir: Callable[[str], bool] = os.path.isdir
	) -> None:
		folders = {}
		for name, value in environ.items():
			# Drive-relative values like 'C:' are not absolute and drop out here.
			if not isabs(value):
				continue
			try:
				if isdir(value):
					folders[name] = normpath(value)
			except OSError:
				pass
		self._entries = sorted(folders.items())

	def __call__(self, query: str) -> 'list[QuicksearchItem] | None':
		if not query.startswith('%') or '\\' in query or '/' in query:
			return None
		name = query[1:]
		if name.endswith('%'):
			name = name[:-1]
		return matched_in_order(
			_MATCHERS, self._entries, name,
			lambda folder, var, highlight: QuicksearchItem(
				folder, '%' + var + '%',
				# Offset 1 for the leading % of the title:
				highlight=[i + 1 for i in highlight], hint=folder
			)
		)
