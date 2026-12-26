from core.command_keywords import COMMAND_KEYWORDS_FILE
from core.commands import content_search
from core.commands.content_search import SearchFileContents, suggest_contents
from core.commands.palette import CommandPalette
from core.content_search import ContentHit
from core.document_text import (
	SEARCH_DOCUMENTS_ENTER_SETTING, SEARCH_DOCUMENTS_SETTING,
)
from core.quicksearch_matchers import match_titles_or_keywords
from core.settings import SETTINGS_FILE
from core.tests.commands import FakePane, FakeSearch, FakeWindow
from fman import QuicksearchExit
from fman.url import as_url
from os.path import abspath, dirname, join
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import call, patch

import json

_ROOT = abspath('proj')
_MODULE = 'core.commands.content_search.'

def _hit(rel_path='src/app.py', line_number=12, text='def foo():'):
	native = join(*rel_path.split('/'))
	return ContentHit(
		join(_ROOT, native), native, line_number, text, [4, 5, 6]
	)

class PaletteNameTest(TestCase):
	def test_palette_shows_one_name(self):
		self.assertEqual(('Search file contents',), SearchFileContents.aliases)
	def test_find_in_files_is_a_keyword(self):
		self.assertIn('find in files', self._keywords())
	def test_find_in_files_rows_keep_the_palette_name(self):
		match = match_titles_or_keywords(
			CommandPalette._MATCHERS, ['search file contents'],
			tuple(self._keywords()), 'find in files'
		)
		self.assertEqual(0, match[1])
	def _keywords(self):
		# core/tests/commands/ -> Plugins/Core/, where the JSON ships.
		path = join(
			dirname(dirname(dirname(dirname(__file__)))),
			COMMAND_KEYWORDS_FILE
		)
		with open(path, 'r', encoding='utf-8') as f:
			return json.load(f)['search_file_contents']

class SuggestContentsTest(TestCase):
	def test_titles_show_path_line_and_text(self):
		item, = suggest_contents([_hit()])
		self.assertEqual('src/app.py:12  def foo():', item.title)
	def test_highlight_is_shifted_past_the_location(self):
		item, = suggest_contents([_hit()])
		self.assertEqual('foo', ''.join(item.title[i] for i in item.highlight))
	def test_rows_hold_the_hit(self):
		hit = _hit()
		item, = suggest_contents([hit])
		self.assertIs(hit, item.value)
	def test_document_rows_show_path_and_text_without_a_line_number(self):
		hit = _hit('docs/report.docx', line_number=None, text='The forecast')
		item, = suggest_contents([hit])
		self.assertEqual('docs/report.docx  The forecast', item.title)
		self.assertEqual('for', ''.join(item.title[i] for i in item.highlight))

class _Pane(FakePane):
	def __init__(self, url):
		super().__init__(url=url)
		self.set_path_calls = []
		self.command_calls = []
		self.cursor = None
	def get_path(self):
		return self._url
	def set_path(self, url, callback=None):
		self.set_path_calls.append(url)
		if callback:
			callback()
	def place_cursor_at(self, url):
		self.cursor = url
	def run_command(self, name, args=None):
		super().run_command(name, args)
		self.command_calls.append((name, args))

class _Stub:
	def __init__(self, *args, **kwargs):
		self.stopped = False
	def start(self):
		pass
	def stop(self):
		self.stopped = True
	def set_refresh(self, fn):
		pass
	def search(self, query):
		pass
	def snapshot(self):
		return []

class SearchFileContentsTest(TestCase):
	def test_content_search_passes_shared_db_and_options_to_index(self):
		from core.commands import file_mention
		db, options = object(), object()
		with patch(_MODULE + 'file_index_db', return_value=db), \
				patch(_MODULE + 'file_index_options', return_value=options), \
				patch(_MODULE + 'file_index_max_entries', return_value=5000), \
				patch(_MODULE + 'FileMentionIndex') as make_index, \
				patch(_MODULE + 'show_quicksearch', return_value=None):
			SearchFileContents(_Pane(as_url(_ROOT)))()
		make_index.assert_called_once_with(
			_ROOT, file_mention.excluded_folders(), db=db, options=options,
			max_entries=5000
		)

	def test_enter_on_descript_ion_hit_selects_commented_file(self):
		with TemporaryDirectory() as folder:
			hit_path = join(folder, 'descript.ion')
			with open(hit_path, 'w', encoding='utf-8') as file:
				file.write('other.txt other comment\n"my file.txt" todo comment')
			hit = ContentHit(hit_path, 'descript.ion', 2, 'todo comment', [0, 1])
			with patch(_MODULE + 'is_text_file', return_value=True), \
					patch(_MODULE + 'show_text_viewer') as viewer:
				pane, _ = self._run(('#todo', hit))
		viewer.assert_not_called()
		self.assertEqual([as_url(folder)], pane.set_path_calls)
		self.assertEqual(as_url(join(folder, 'my file.txt')), pane.cursor)
	def test_enter_on_unparsable_descript_ion_hit_opens_viewer(self):
		with TemporaryDirectory() as folder:
			hit_path = join(folder, 'descript.ion')
			with open(hit_path, 'w', encoding='utf-8') as file:
				file.write('line-without-space')
			hit = ContentHit(hit_path, 'descript.ion', 1, 'line-without-space', [0])
			with patch(_MODULE + 'is_text_file', return_value=True), \
					patch(_MODULE + 'show_text_viewer') as viewer:
				pane, _ = self._run(('#space', hit))
		viewer.assert_called_once_with(pane, as_url(hit_path), line=1)
		self.assertEqual([], pane.set_path_calls)
	def test_enter_on_a_text_file_opens_the_viewer_at_the_line(self):
		hit = _hit()
		with patch(_MODULE + 'is_text_file', return_value=True), \
				patch(_MODULE + 'show_text_viewer') as viewer:
			pane, stubs = self._run(('#foo', hit))
		viewer.assert_called_once_with(pane, as_url(hit.path), line=12)
		self.assertTrue(all(stub.stopped for stub in stubs))
	def test_enter_on_a_file_that_is_no_longer_text_selects_it(self):
		hit = _hit()
		with patch(_MODULE + 'is_text_file', return_value=False), \
				patch(_MODULE + 'show_text_viewer') as viewer:
			pane, _ = self._run(('#foo', hit))
		viewer.assert_not_called()
		self.assertEqual([as_url(join(_ROOT, 'src'))], pane.set_path_calls)
		self.assertEqual(as_url(hit.path), pane.cursor)
	def test_enter_on_a_document_honors_the_setting(self):
		hit = _hit('docs/report.docx', line_number=None)
		hit_url = as_url(hit.path)
		for mode in (None, 'select', 'open', 'unknown'):
			with self.subTest(mode=mode):
				settings = {}
				if mode is not None:
					settings[SEARCH_DOCUMENTS_ENTER_SETTING] = mode
				with patch('core.settings.load_json', return_value=settings), \
						patch(_MODULE + 'is_text_file', return_value=True), \
						patch(_MODULE + 'show_text_viewer') as viewer:
					pane, _ = self._run(('#foo', hit))
				viewer.assert_not_called()
				if mode == 'open':
					self.assertEqual(
						[('open_file', {'url': hit_url})], pane.command_calls
					)
					self.assertEqual([], pane.set_path_calls)
				else:
					self.assertEqual([], pane.command_calls)
					self.assertEqual(
						[as_url(dirname(hit.path))], pane.set_path_calls
					)
					self.assertEqual(hit_url, pane.cursor)
	def test_switch_runs_the_other_popup(self):
		result = QuicksearchExit('@md', 'file_mention', from_text=True)
		pane, stubs = self._run(result)
		self.assertEqual(['file_mention'], pane.commands_run)
		self.assertTrue(all(stub.stopped for stub in stubs))
	def test_switch_query_does_not_double_the_prefix(self):
		with patch(_MODULE + 'show_quicksearch', return_value=None) as show, \
				patch(_MODULE + 'FileMentionIndex', _Stub), \
				patch(_MODULE + 'ContentSearch', _Stub):
			SearchFileContents(_Pane(as_url(_ROOT)))(
				query='#todo', continue_typing=True
			)
		self.assertEqual('#todo', show.call_args.kwargs['query'])
		self.assertEqual(5, show.call_args.kwargs['select_from'])
	def test_non_local_folder_shows_a_message(self):
		pane = _Pane('zip://C:/a.zip')
		with patch(_MODULE + 'show_quicksearch') as show, \
				patch(_MODULE + 'show_status_message') as msg:
			SearchFileContents(pane)()
		show.assert_not_called()
		msg.assert_called_once()
	def test_typing_delay_is_read_on_each_open(self):
		for delay_ms, seconds in ((400, 0.4), (0, 0)):
			_, make_search = self._get_items(FakeSearch(), delay_ms)
			self.assertEqual(
				seconds, make_search.call_args.kwargs['delay_seconds']
			)
	def test_document_search_setting_is_read_on_each_open(self):
		pane = _Pane(as_url(_ROOT))
		command = SearchFileContents(pane)
		settings = {}
		with patch('core.settings.load_json', return_value=settings), \
				patch(_MODULE + 'FileMentionIndex', _Stub), \
				patch(_MODULE + 'ContentSearch', side_effect=_Stub) as make_search, \
				patch(_MODULE + 'show_quicksearch', return_value=None):
			command()
			settings[SEARCH_DOCUMENTS_SETTING] = True
			command()
			settings[SEARCH_DOCUMENTS_SETTING] = False
			command()
		self.assertEqual(
			[False, True, False],
			[entry.kwargs['documents'] for entry in make_search.call_args_list]
		)
	def test_unfinished_search_without_hits_is_pending(self):
		search = FakeSearch()
		get_items, _ = self._get_items(search)
		self.assertIsNone(get_items('#foo'))
		self.assertEqual(['foo'], search.queries)
	def test_finished_search_without_hits_is_empty(self):
		get_items, _ = self._get_items(FakeSearch(done=True))
		self.assertEqual([], get_items('#foo'))
	def test_hits_show_before_the_search_ends(self):
		hit = _hit()
		get_items, _ = self._get_items(FakeSearch([hit]))
		self.assertEqual([hit], [i.value for i in get_items('#foo')])
	def _get_items(self, search, delay_ms=150):
		with patch(_MODULE + 'FileMentionIndex', _Stub), \
				patch(_MODULE + 'typing_delay_ms', return_value=delay_ms), \
				patch(_MODULE + 'ContentSearch', return_value=search) as make, \
				patch(_MODULE + 'show_quicksearch', return_value=None) as show:
			SearchFileContents(_Pane(as_url(_ROOT)))()
		return show.call_args.args[0], make
	def _run(self, result):
		pane = _Pane(as_url(_ROOT))
		stubs = []
		def make(*args, **kwargs):
			stubs.append(_Stub(*args, **kwargs))
			return stubs[-1]
		with patch(_MODULE + 'FileMentionIndex', make), \
				patch(_MODULE + 'ContentSearch', make), \
				patch(_MODULE + 'show_quicksearch', return_value=result):
			SearchFileContents(pane)()
		return pane, stubs

class ToggleDocumentSearchTest(TestCase):
	def test_toggle_saves_and_reports_both_states(self):
		command = content_search.ToggleDocumentSearch(FakeWindow())
		settings = {}
		def save_settings(json_name, values):
			settings.update(values)
		with patch('core.settings.load_json', return_value=settings), \
				patch('core.settings.save_json', side_effect=save_settings) as save, \
				patch(_MODULE + 'show_status_message') as status:
			command()
			command()
		self.assertEqual([
			call(SETTINGS_FILE, {SEARCH_DOCUMENTS_SETTING: True}),
			call(SETTINGS_FILE, {SEARCH_DOCUMENTS_SETTING: False}),
		], save.call_args_list)
		self.assertEqual([
			call('Document content search: on', timeout_secs=3),
			call('Document content search: off', timeout_secs=3),
		], status.call_args_list)
