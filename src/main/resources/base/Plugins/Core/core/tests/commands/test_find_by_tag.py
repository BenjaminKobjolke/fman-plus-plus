from core.comment_index import CommentEntry
from core.commands.find_by_tag import FindByColor, FindByComment, \
	colored_folders_below, suggest_comments
from core.tests.commands import FakePane
from fman.url import as_url
from os.path import abspath, join
from unittest import TestCase
from unittest.mock import patch

_ROOT = abspath('proj')

def _entry(rel_path, comment, is_dir=False):
	native = join(*rel_path.split('/'))
	return CommentEntry(join(_ROOT, native), native, is_dir, comment)

class SuggestCommentsTest(TestCase):
	def test_substring_ranks_above_words_above_loose_letters(self):
		entries = [
			_entry('loose.txt', 'e x p o r t'),
			_entry('words.txt', 'port of ex'),
			_entry('exact.txt', 'export'),
			_entry('sub.txt', 'report export'),
		]
		titles = [i.title for i in suggest_comments(entries, 'export')]
		self.assertEqual(['exact.txt', 'sub.txt', 'loose.txt'], titles)
		titles = [i.title for i in suggest_comments(entries, 'port ex')]
		self.assertEqual(['sub.txt', 'words.txt', 'exact.txt'], titles)
	def test_words_match_in_any_order(self):
		entries = [_entry('ryd/invoice.pdf', 'invoice ryd pdf')]
		titles = [i.title for i in suggest_comments(entries, 'pdf ryd')]
		self.assertEqual(['ryd/invoice.pdf'], titles)
	def test_second_line_of_a_comment_matches(self):
		entries = [_entry('a.txt', 'first\nsecond')]
		item, = suggest_comments(entries, 'second')
		self.assertEqual('first', item.hint)
	def test_tag_finds_tagged_items(self):
		entries = [
			_entry('a.txt', 'draft #export'), _entry('b.txt', 'no tag'),
			_entry('dir', '#export', is_dir=True),
		]
		titles = [i.title for i in suggest_comments(entries, '#export')]
		self.assertEqual(['a.txt', 'dir/'], titles)
	def test_empty_query_lists_everything(self):
		entries = [_entry('a.txt', 'x'), _entry('b.txt', 'y')]
		self.assertEqual(2, len(suggest_comments(entries, '')))

class ColoredFoldersBelowTest(TestCase):
	COLORS = {
		'file:///C:/projects': 'blue',
		'file:///C:/projects/a': 'blue',
		'file:///C:/projects/a/b': 'red',
		'file:///C:/projects2/c': 'blue',
	}
	def test_keeps_only_strict_descendants_of_the_colour(self):
		self.assertEqual(
			['file:///C:/projects/a'],
			colored_folders_below(self.COLORS, 'file:///C:/projects', 'blue')
		)
		self.assertEqual(
			['file:///C:/projects/a/b'],
			colored_folders_below(self.COLORS, 'file:///C:/projects', 'red')
		)
	def test_ignores_url_case_on_windows(self):
		with patch('core.commands.find_by_tag.PLATFORM', 'Windows'):
			self.assertEqual(
				['file:///C:/projects/a'],
				colored_folders_below(
					self.COLORS, 'file:///c:/Projects', 'blue'
				)
			)

class _Pane(FakePane):
	def __init__(self, url):
		super().__init__(url=url)
		self.set_path_calls = []
		self.cursor = None
	def get_path(self):
		return self._url
	def set_path(self, url, callback=None):
		self.set_path_calls.append(url)
		if callback:
			callback()
	def place_cursor_at(self, url):
		self.cursor = url

class _StubIndex:
	def __init__(self, root, excluded):
		self.stopped = False
	def start(self):
		pass
	def stop(self):
		self.stopped = True
	def set_refresh(self, fn):
		pass
	def snapshot(self):
		return []

class FindByCommentTest(TestCase):
	def test_non_local_folder_shows_a_message(self):
		pane = _Pane('zip://C:/a.zip')
		with patch('core.commands.find_by_tag.show_quicksearch') as show, \
				patch('core.commands.find_by_tag.show_status_message') as msg:
			FindByComment(pane)()
		show.assert_not_called()
		msg.assert_called_once()
	def test_enter_on_a_file_places_the_cursor_on_it(self):
		path = join(_ROOT, 'tools', 'a.txt')
		pane = _Pane(as_url(_ROOT))
		result = ('x', CommentEntry(path, 'a.txt', False, 'x'))
		with patch('core.commands.find_by_tag.CommentIndex', _StubIndex), \
				patch(
					'core.commands.find_by_tag.show_quicksearch',
					return_value=result
				):
			FindByComment(pane)()
		self.assertEqual([as_url(join(_ROOT, 'tools'))], pane.set_path_calls)
		self.assertEqual(as_url(path), pane.cursor)

class FindByColorTest(TestCase):
	def test_no_coloured_folders_shows_a_message(self):
		pane = _Pane('file:///C:/projects')
		with patch('core.commands.find_by_tag.load_colors', return_value={}), \
				patch(
					'core.commands.find_by_tag.show_quicksearch',
					return_value=('', 'blue')
				) as show, \
				patch('core.commands.find_by_tag.show_status_message') as msg:
			FindByColor(pane)()
		self.assertEqual(1, show.call_count)
		msg.assert_called_once()
	def test_enter_selects_the_folder_in_its_parent(self):
		pane = _Pane('file:///C:/projects')
		colors = {'file:///C:/projects/a': 'blue'}
		with patch('core.commands.find_by_tag.load_colors', return_value=colors), \
				patch('core.commands.find_by_tag.is_dir', return_value=True), \
				patch(
					'core.commands.find_by_tag.show_quicksearch',
					side_effect=[('', 'blue'), ('', 'file:///C:/projects/a')]
				):
			FindByColor(pane)()
		self.assertEqual(['file:///C:/projects'], pane.set_path_calls)
		self.assertEqual('file:///C:/projects/a', pane.cursor)
	def test_colour_picker_has_no_none_row(self):
		pane = _Pane('file:///C:/projects')
		with patch(
			'core.commands.find_by_tag.show_quicksearch', return_value=None
		) as show:
			FindByColor(pane)()
		suggest = show.call_args.args[0]
		self.assertNotIn('none', [item.value for item in suggest('')])
