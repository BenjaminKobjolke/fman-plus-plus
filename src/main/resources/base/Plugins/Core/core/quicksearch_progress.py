"""Text for file and content search progress, independent of fman and Qt."""

SETTING_KEY = 'quicksearch_progress'


def mention_progress(mode, count, done, truncated, texts, checking=False):
	mode = normalize_mode(mode)
	if mode == 'off':
		return None
	if mode == 'bar':
		return not done, ''
	if not done:
		return True, _format(texts, 'checking' if checking else 'indexing', count)
	template = 'limit' if truncated else 'files'
	return False, _format(texts, template, count)


def content_progress(mode, query, files_read, indexed, done, index_done, texts,
		checking=False):
	mode = normalize_mode(mode)
	if mode == 'off':
		return None
	if not query:
		if mode == 'bar':
			return not index_done, ''
		return not index_done, _format(
			texts, 'checking' if checking and not index_done else 'indexing', indexed
		)
	if mode == 'bar':
		return not done, ''
	if not done:
		return True, texts['searching'] % (
			_format_number(files_read), _format_number(indexed)
		)
	return False, _format(texts, 'searched', files_read)


def normalize_mode(mode):
	return mode if mode in ('count', 'bar', 'off') else 'count'


def _format(texts, key, number):
	return texts[key] % _format_number(number)


def _format_number(number):
	return '{:,}'.format(number)
