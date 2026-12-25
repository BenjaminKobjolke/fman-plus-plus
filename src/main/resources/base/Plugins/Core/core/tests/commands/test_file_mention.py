from collections.abc import Callable
from core.commands.file_mention import FileMention, suggest_mentions
from core.file_mention_index import IndexEntry, MAX_ENTRIES
from core.mention_search import MentionHit, rank_mentions
from core.tests.commands import FakePane, FakeSearch
from fman import QuicksearchExit, show_quicksearch
from fman.impl.quicksearch import Quicksearch
from fman.impl.theme import Theme
from fman.impl.widgets import MainWindow
from fman.url import as_url
from os.path import abspath, join
from pathlib import Path
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QWidget
from unittest import TestCase
from unittest.mock import patch

_ROOT = abspath('proj')

def _entry(rel_path, is_dir=False):
	native = join(*rel_path.split('/'))
	return IndexEntry(join(_ROOT, native), native, is_dir)

class SuggestMentionsTest(TestCase):
	ENTRIES = [
		_entry('tools', is_dir=True), _entry('CLAUDE.md'),
		_entry('mod_loader.py'), _entry('tools/CLAUDE.md'),
		_entry('tickets/17057/plan.md'),
	]
	def test_name_prefix_ranks_above_substring_above_loose(self):
		titles = [i.title for i in suggest_mentions(self.ENTRIES, 'md')]
		self.assertEqual([
			'CLAUDE.md', 'tools/CLAUDE.md', 'tickets/17057/plan.md',
			'mod_loader.py'
		], titles)
	def test_every_word_must_appear_in_the_path(self):
		entries = [
			_entry('Rechnung_cip_ JFA_Reality_Webpage'),
			_entry('ryd/invoice.pdf'),
		]
		titles = [i.title for i in suggest_mentions(entries, '@pdf ryd')]
		self.assertEqual(['ryd/invoice.pdf'], titles)
	def test_several_words_find_no_scattered_letters(self):
		entries = [
			_entry('2026_10_05_Streifen.sync-conflict-20261104-ESYBYDW.pdf'),
			_entry('ryd/2026_11_16_invoice.pdf'),
		]
		titles = [
			i.title for i in suggest_mentions(entries, '@ryd pdf 2026 11 16')
		]
		self.assertEqual(['ryd/2026_11_16_invoice.pdf'], titles)
	def test_name_prefix_comes_first(self):
		titles = [i.title for i in suggest_mentions(self.ENTRIES, 'plan')]
		self.assertEqual(['tickets/17057/plan.md'], titles)
	def test_mention_prefix_is_ignored(self):
		self.assertEqual(
			[i.title for i in suggest_mentions(self.ENTRIES, 'md')],
			[i.title for i in suggest_mentions(self.ENTRIES, '@md')]
		)
	def test_folders_end_in_a_slash_and_rows_hold_absolute_paths(self):
		item, = suggest_mentions(self.ENTRIES, 'tool')[:1]
		self.assertEqual('tools/', item.title)
		self.assertEqual(join(_ROOT, 'tools'), item.value.path)
	def test_empty_query_keeps_index_order(self):
		titles = [i.title for i in suggest_mentions(self.ENTRIES, '@')]
		self.assertEqual('tools/', titles[0])
		self.assertEqual(len(self.ENTRIES), len(titles))
	def test_rows_are_capped(self):
		entries = [_entry('f%d.md' % i) for i in range(10)]
		with patch('core.commands.file_mention.RESULT_LIMIT', 3):
			self.assertEqual(3, len(suggest_mentions(entries, 'md')))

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
	def __init__(self, root, excluded, **kwargs):
		self.root, self.excluded = root, excluded
		self.started = self.stopped = False
	def start(self):
		self.started = True
	def stop(self):
		self.stopped = True
	def set_refresh(self, fn):
		pass
	def snapshot(self):
		return []

class FileMentionCommandTest(TestCase):
	def test_file_index_max_entries_accepts_only_positive_int(self):
		from core.commands import file_mention
		with patch.object(file_mention, 'get_setting', return_value=5000):
			self.assertEqual(5000, file_mention.file_index_max_entries())
		for invalid in (0, -1, 'abc', True):
			with patch.object(file_mention, 'get_setting', return_value=invalid):
				self.assertEqual(MAX_ENTRIES, file_mention.file_index_max_entries())
	def test_file_index_options_read_settings_on_each_call(self):
		from core.commands import file_mention
		with patch.object(
			file_mention, 'get_setting', side_effect=('walk', 45, 12)
		) as get_setting:
			options = file_mention.file_index_options()
		self.assertEqual(('walk', 45, 12), options)
		self.assertEqual(3, get_setting.call_count)
	def test_file_index_db_is_shared_and_created_under_local(self):
		from core.commands import file_mention
		with patch.object(file_mention, '_file_index_db', None), \
				patch.object(file_mention, 'DATA_DIRECTORY', _ROOT), \
				patch.object(file_mention, 'FileIndexDb') as make_db:
			first = file_mention.file_index_db()
			second = file_mention.file_index_db()
		self.assertIs(first, second)
		make_db.assert_called_once_with(
			join(_ROOT, 'Local', 'file_index.sqlite3')
		)
	def test_file_mention_passes_shared_db_and_options_to_index(self):
		from core.commands import file_mention
		db, options = object(), object()
		with patch.object(file_mention, 'file_index_db', return_value=db), \
				patch.object(
					file_mention, 'file_index_options', return_value=options
				), patch.object(
					file_mention, 'file_index_max_entries', return_value=5000
				), \
				patch.object(file_mention, 'FileMentionIndex') as make_index, \
				patch.object(file_mention, 'show_quicksearch', return_value=None):
			FileMention(_Pane(as_url(_ROOT)))()
		make_index.assert_called_once_with(
			_ROOT, file_mention.excluded_folders(), db=db, options=options,
			max_entries=5000
		)

	def test_enter_on_a_folder_opens_it(self):
		pane, index = self._run(join(_ROOT, 'tools'), is_dir=True)
		self.assertEqual([as_url(join(_ROOT, 'tools'))], pane.set_path_calls)
		self.assertTrue(index.started and index.stopped)
	def test_enter_on_a_file_places_the_cursor_on_it(self):
		path = join(_ROOT, 'tools', 'CLAUDE.md')
		pane, _ = self._run(path, is_dir=False)
		self.assertEqual([as_url(join(_ROOT, 'tools'))], pane.set_path_calls)
		self.assertEqual(as_url(path), pane.cursor)
	def test_switch_runs_the_other_popup(self):
		result = QuicksearchExit('md', 'go_to', from_text=True)
		pane, index = self._run(result=result)
		self.assertEqual(['go_to'], pane.commands_run)
		self.assertTrue(index.stopped)
	def test_non_local_folder_shows_a_message(self):
		pane = _Pane('zip://C:/a.zip')
		with patch('core.commands.file_mention.show_quicksearch') as show, \
				patch('core.commands.file_mention.show_status_message') as msg:
			FileMention(pane)()
		show.assert_not_called()
		msg.assert_called_once()
	def test_switch_query_does_not_double_the_prefix(self):
		pane = _Pane(as_url(_ROOT))
		with patch('core.commands.file_mention.FileMentionIndex', _StubIndex), \
				patch(
					'core.commands.file_mention.show_quicksearch',
					return_value=None
				) as show:
			FileMention(pane)(query='@md', continue_typing=True)
		self.assertEqual('@md', show.call_args.kwargs['query'])
		self.assertEqual(3, show.call_args.kwargs['select_from'])
	def test_typing_delay_is_read_on_each_open(self):
		for settings, seconds in (({}, 0.15), ({'typing_delay_ms': 400}, 0.4),
		                          ({'typing_delay_ms': 0}, 0)):
			with self.subTest(settings=settings):
				shown, make_search, load_settings = self._open_with_search(
					FakeSearch(), settings=settings
				)
				load_settings.assert_called_once()
				self.assertEqual(
					seconds, make_search.call_args.kwargs['delay_seconds']
				)
				self.assertEqual(
					seconds > 0, shown.kwargs['hold_results_while_typing']
				)
	def test_unfinished_search_without_hits_is_pending(self):
		search = FakeSearch()
		get_items = self._get_items(search)
		self.assertIsNone(get_items('@md'))
		self.assertEqual(['md'], search.queries)
	def test_finished_search_without_hits_is_empty(self):
		get_items = self._get_items(FakeSearch(done=True))
		self.assertEqual([], get_items('@md'))
	def test_hits_show_before_the_search_ends(self):
		hit = (_entry('CLAUDE.md'), 'CLAUDE.md', [])
		get_items = self._get_items(FakeSearch([hit]))
		self.assertEqual(['CLAUDE.md'], [i.title for i in get_items('@md')])
	def test_dialog_holds_provider_results_and_uses_the_current_query(self):
		app = QApplication.instance() or QApplication([])
		for suffix in ('0000.txt', '00000.txt'):
			with self.subTest(suffix=suffix):
				search = _ControlledMentionSearch()
				pane = _Pane(as_url(_ROOT))
				matching = suffix == '0000.txt'
				window = _MentionWindow(app, lambda dialog: self._check_dialog(
					dialog, search, suffix, matching
				))
				self.addCleanup(window.close)
				with patch('fman.impl.quicksearch.OLD_ROWS_MS', 60_000):
					self._open_with_search(search, window=window, pane=pane)
				if matching:
					self.assertEqual(as_url(join(_ROOT, 'file_00000.txt')), pane.cursor)
				else:
					self.assertEqual([], pane.set_path_calls)
	def _check_dialog(self, dialog, search, suffix, matching):
		dialog._query.setText('@file_0')
		search.complete()
		model = dialog._items.model()
		self.assertEqual(2, model.rowCount())
		QTest.keyClicks(dialog._query, suffix)
		self.assertEqual('file_0' + suffix, search.queries[-1])
		self.assertEqual(2, model.rowCount())
		if matching:
			QTest.keyClick(dialog._query, Qt.Key_Return)
			self.assertTrue(dialog.isVisible())
			self.assertIsNone(dialog.get_result())
			search.complete()
			self.assertFalse(dialog.isVisible())
		else:
			search.complete()
			self.assertEqual(2, model.rowCount())
			timer = dialog._typing_hold._timer
			self.assertTrue(timer.isActive())
			timer.stop()
			timer.timeout.emit()
			self.assertEqual(0, model.rowCount())
			QTest.keyClick(dialog._query, Qt.Key_Return)
			self.assertEqual(('@file_0' + suffix, None), dialog.get_result())
	def _get_items(self, search):
		shown, _, _ = self._open_with_search(search)
		return shown.args[0]
	def _open_with_search(self, search, *, settings=None, window=None, pane=None):
		module = 'core.commands.file_mention.'
		with patch(module + 'FileMentionIndex', _StubIndex), patch(
			module + 'file_index_db', return_value=None
		), patch(module + 'normalize_mode', return_value='off'), patch(
			'fman.impl.typing_delay.load_json', return_value=settings or {}
		) as load_settings, patch(
			module + 'MentionSearch', autospec=True, return_value=search
		) as make, patch('fman._get_ui', return_value=window), patch(
			module + 'show_quicksearch', return_value=None,
			side_effect=show_quicksearch if window is not None else None
		) as show:
			FileMention(pane or _Pane(as_url(_ROOT)))()
		return show.call_args, make, load_settings
	def _run(self, path=None, is_dir=False, result=None):
		pane = _Pane(as_url(_ROOT))
		indexes = []
		def make_index(root, excluded, **kwargs):
			indexes.append(_StubIndex(root, excluded))
			return indexes[-1]
		if result is None:
			result = ('@x', IndexEntry(path, 'x', is_dir))
		with patch('core.commands.file_mention.FileMentionIndex', make_index), \
				patch(
					'core.commands.file_mention.show_quicksearch',
					return_value=result
				):
			FileMention(pane)()
		return pane, indexes[0]


class _ControlledMentionSearch(FakeSearch):
	"""Advance each query to completion under the test's control."""

	def search(self, query: str) -> None:
		if not self.queries or self.queries[-1] != query:
			super().search(query)
			self._hits, self.done = (), False

	def snapshot(self) -> list[MentionHit]:
		return list(self._hits)

	def set_refresh(self, fn: Callable[[], None]) -> None:
		self._refresh = fn

	def complete(self) -> None:
		entries = [_entry('file_00001.txt'), _entry('file_00000.txt')]
		self._hits = rank_mentions(entries, self.queries[-1])
		self.done = True
		self._refresh()


class _MentionWindow(QWidget):
	"""Use the real popup factory with a test-controlled dialog interaction."""

	show_quicksearch = MainWindow.show_quicksearch.__wrapped__

	def __init__(
		self, app: QApplication, drive_dialog: Callable[[Quicksearch], None]
	) -> None:
		super().__init__()
		self._app = app
		self._theme = Theme(app, [])
		self._theme.load(Path(__file__).resolve().parents[3] / 'Theme.css')
		self._quicksearch_width = None
		self._drive_dialog = drive_dialog
		self.resize(1600, 900)

	def exec_dialog(self, dialog: Quicksearch) -> None:
		dialog.show()
		try:
			self._drive_dialog(dialog)
		finally:
			dialog.close()
