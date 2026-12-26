from core.color_label_operations import apply_moves
from core.color_label_results import MoveKind, MoveResult, snapshot_labels
from core.comment_index import CommentEntry
from core.commands.find_by_tag import _PICK_COLOR, FindByColor, \
	FindByComment, colored_folders_below, suggest_comments
from core.folder_colors import set_colors
from core.fs.local import LocalFileSystem
from core.tests.commands import FakePane
from core.tests.test_color_label_results import LabelProfileTestCase
from fman import PLATFORM
from fman.impl.plugins.mother_fs import MotherFileSystem
from fman.url import as_url
from os.path import abspath, join
from unittest import TestCase, skipUnless
from unittest.mock import patch

_ROOT = abspath('proj')
_FIND_BY_TAG = 'core.commands.find_by_tag.'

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
	def test_keeps_only_strict_descendants_with_their_colour(self):
		self.assertEqual(
			[('file:///C:/projects/a', 'blue'), ('file:///C:/projects/a/b', 'red')],
			colored_folders_below(self.COLORS, 'file:///C:/projects')
		)
	def test_ignores_url_case_on_windows(self):
		with patch('core.commands.find_by_tag.PLATFORM', 'Windows'):
			self.assertEqual(
				[('file:///C:/projects/a', 'blue'), ('file:///C:/projects/a/b', 'red')],
				colored_folders_below(self.COLORS, 'file:///c:/Projects')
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

_COLORS = {
	'file:///C:/projects/a': 'green',
	'file:///C:/projects/b': 'red',
	'file:///C:/projects/c': 'green',
}

class FindByColorTest(TestCase):
	def _run(self, results, colors=_COLORS, missing=(), url='file:///C:/projects'):
		"""Run the command; return the pane and each suggest fn it showed."""
		pane = _Pane(url)
		with patch('core.commands.find_by_tag.load_colors', return_value=colors), \
				patch(
					'core.commands.find_by_tag.exists',
					side_effect=lambda url: url not in missing
				), \
				patch(
					'core.commands.find_by_tag.show_quicksearch',
					side_effect=results
				) as show, \
				patch('core.commands.find_by_tag.show_status_message') as msg:
			FindByColor(pane)()
		self.msg = msg
		return pane, [call.args[0] for call in show.call_args_list]
	def test_no_coloured_items_shows_a_message(self):
		pane, shown = self._run([], colors={})
		self.assertEqual([], shown)
		self.msg.assert_called_once_with(
			'No coloured items below this folder.', timeout_secs=3
		)
	def test_lists_every_colour_with_the_colour_as_hint(self):
		_, (suggest,) = self._run([None])
		rows = suggest('')
		self.assertIs(_PICK_COLOR, rows[0].value)
		self.assertEqual(
			[('a', 'green'), ('b', 'red'), ('c', 'green')],
			[(row.title, row.hint) for row in rows[1:]]
		)
	def test_typing_a_colour_narrows_and_keeps_the_pick_row_first(self):
		_, (suggest,) = self._run([None])
		rows = suggest('green')
		self.assertIs(_PICK_COLOR, rows[0].value)
		self.assertEqual(['a', 'c'], [row.title for row in rows[1:]])
	def test_enter_selects_the_folder_in_its_parent(self):
		pane, shown = self._run([('', 'file:///C:/projects/a')])
		self.assertEqual(1, len(shown))
		self.assertEqual(['file:///C:/projects'], pane.set_path_calls)
		self.assertEqual('file:///C:/projects/a', pane.cursor)
	def test_pick_row_lists_only_the_picked_colour(self):
		pane, shown = self._run([
			('', _PICK_COLOR), ('', 'red'), ('', 'file:///C:/projects/b')
		])
		rows = shown[2]('')
		self.assertEqual([('b', 'red')], [(row.title, row.hint) for row in rows])
		self.assertEqual('file:///C:/projects/b', pane.cursor)
	def test_picked_colour_without_items_shows_a_message(self):
		pane, shown = self._run([('', _PICK_COLOR), ('', 'blue')])
		self.assertEqual(2, len(shown))
		self.msg.assert_called_once_with(
			'No coloured items below this folder.', timeout_secs=3
		)
	def test_moved_folder_is_skipped_without_an_error(self):
		_, (suggest,) = self._run([None], missing={'file:///C:/projects/a'})
		self.assertEqual(['b', 'c'], [row.title for row in suggest('')[1:]])
	def test_colour_picker_has_no_none_row(self):
		_, shown = self._run([('', _PICK_COLOR), None])
		self.assertNotIn('none', [item.value for item in shown[1]('')])

	def test_root_search_shows_relative_names_and_skips_the_root_label(self) -> None:
		for root, relative in (
			('file:///', 'folder/report.txt'),
			('file://', 'C:/folder/report.txt'),
		):
			with self.subTest(root=root):
				file = root + relative
				_, (suggest,) = self._run(
					[None], colors={root: 'red', file: 'blue'}, url=root
				)
				self.assertEqual(
					[(file, relative)],
					[(row.value, row.title) for row in suggest('')[1:]]
				)


class FindStoredColorsTest(LabelProfileTestCase):
	def setUp(self) -> None:
		super().setUp()
		local = LocalFileSystem()
		filesystem = MotherFileSystem(None)
		filesystem.add_child(local.scheme, local)
		self.enterContext(patch('fman.fs._get_mother_fs', return_value=filesystem))
		self.show = self.enterContext(patch(_FIND_BY_TAG + 'show_quicksearch'))

	def test_searches_explicit_labels_for_files_and_folders(self) -> None:
		file = self.item('work/nested/report.txt', 'green')
		root = self.folder / 'work'
		set_colors([as_url(root), as_url(file.parent)], 'red')
		self.item('work/nested/unlabelled.txt')
		self.item('work-backup/labelled.txt', 'green')
		gone = self.item('work/deleted.txt', 'green')
		gone.unlink()
		moved = self.item('work/moved.txt', 'red')
		moved.rename(root / 'external-rename.txt')
		pane = _Pane(as_url(root))
		self.show.side_effect = [('', _PICK_COLOR), ('', 'green'), ('', as_url(file))]

		FindByColor(pane)()

		self.assertEqual(3, self.show.call_count)
		initial, _, filtered = self.show.call_args_list
		self.assertEqual('Coloured items', initial.kwargs['title'])
		self.assertEqual('Coloured items', filtered.kwargs['title'])
		rows = initial.args[0]('')
		self.assertIs(_PICK_COLOR, rows[0].value)
		self.assertEqual(
			[('nested', 'red'), ('nested/report.txt', 'green')],
			[(row.title, row.hint) for row in rows[1:]]
		)
		self.assertEqual(
			[as_url(file)], [row.value for row in initial.args[0]('green report')[1:]]
		)
		self.assertEqual([as_url(file)], [row.value for row in filtered.args[0]('')])
		self.assertEqual([as_url(file.parent)], pane.set_path_calls)
		self.assertEqual(as_url(file), pane.cursor)

	def test_finds_the_confirmed_destination_after_reopening_the_profile(self) -> None:
		source = self.item('work/report.txt', 'blue')
		target = self.folder / 'work' / 'nested' / source.name
		target.parent.mkdir()
		snapshot = snapshot_labels([as_url(source)])
		source.rename(target)
		move = MoveResult(as_url(source), as_url(target), MoveKind.ITEM)
		apply_moves(snapshot, [move])
		pane = _Pane(as_url(source.parent))
		self.show.return_value = None

		with patch('fman._get_plugin_support', return_value=self.reopen_profile()):
			FindByColor(pane)()

		self.show.assert_called_once()
		rows = self.show.call_args.args[0]('blue')
		self.assertEqual(
			[(as_url(target), 'nested/report.txt', 'blue')],
			[(row.value, row.title, row.hint) for row in rows[1:]]
		)

	@skipUnless(PLATFORM == 'Windows', 'Requires case-insensitive Windows paths')
	def test_matches_labelled_file_under_differently_cased_windows_folder(self) -> None:
		file = self.item('Work/Report.txt', 'red')
		pane = _Pane(as_url(self.folder / 'WORK'))
		self.show.return_value = ('', as_url(file))

		FindByColor(pane)()

		self.show.assert_called_once()
		row, = self.show.call_args.args[0]('red')[1:]
		self.assertEqual('Report.txt', row.title)
		self.assertEqual([as_url(file.parent)], pane.set_path_calls)
		self.assertEqual(as_url(file), pane.cursor)
