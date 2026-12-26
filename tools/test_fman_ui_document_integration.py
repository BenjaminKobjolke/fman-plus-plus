"""Exercise document search and opening through Core and the driver CLI."""

from collections.abc import Iterator
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from typing import TYPE_CHECKING
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from test_fman_ui_document_opening import create_document_session

from document_fixture_models import MANIFEST_NAME, DocumentOpenReceiptsJson
from document_fixtures import make_document_fixtures
from fixtures import CORE_SETTINGS_PATH
from session_reaper import SESSION_FILE
from session_select import CURRENT_FILE

if TYPE_CHECKING:
	from core.content_search import ContentSearch

_DRIVER = Path(__file__).resolve().with_name('fman_ui') / 'fman_ui.py'
_TOOLS = _DRIVER.parents[1]
_SRC = _TOOLS.parent / 'src' / 'main'
_RECEIPTS = 'document-open-receipts'
_SCAN_WAIT_SECONDS = 5


def _run_isolated_core(root: Path, entry_point: str, *args: str) -> object:
	# The driver suite can import fman and Core stubs. Start fresh for real Core.
	core = _SRC / 'resources' / 'base' / 'Plugins' / 'Core'
	environment = {
		**os.environ,
		'PYTHONPATH': os.pathsep.join(map(str, (_TOOLS, _SRC / 'python', core))),
		'FMAN_DATA_DIRECTORY': str(root / 'profile'),
		'QT_QPA_PLATFORM': 'offscreen',
	}
	result = subprocess.run([
		sys.executable, '-c',
		f'from test_fman_ui_document_integration import {entry_point}; '
		f'import sys; {entry_point}(*sys.argv[1:])',
		str(root), *args,
	], env=environment, capture_output=True, encoding='utf-8', timeout=20)
	if result.returncode:
		raise AssertionError(result.stdout + result.stderr)
	return json.loads(result.stdout)


class _DocumentSessionCase(TestCase):
	def setUp(self) -> None:
		self._temp = Path(self.enterContext(TemporaryDirectory())).resolve()
		self._sessions = self._temp / 'fman-ui'
		self._manifest = create_document_session(self._sessions / uuid4().hex)

	def _cli(self, *args: str) -> subprocess.CompletedProcess[str]:
		return subprocess.run([sys.executable, str(_DRIVER), _RECEIPTS, *args],
			env={**os.environ, 'TEMP': str(self._temp)}, capture_output=True,
			encoding='utf-8', timeout=10)

	def _read_cli(self) -> DocumentOpenReceiptsJson:
		result = self._cli('--session', self._manifest.session_id)
		self.assertEqual(0, result.returncode, result.stdout + result.stderr)
		return json.loads(result.stdout)


class DocumentReceiptCliTest(_DocumentSessionCase):
	def test_explicit_session_is_required_exactly_once(self) -> None:
		session = ('--session', self._manifest.session_id)
		missing = self._cli()
		self.assertEqual(2, missing.returncode, missing.stderr)
		self.assertIn('the following arguments are required: --session', missing.stderr)
		duplicate = self._cli(*session, *session)
		self.assertEqual(2, duplicate.returncode, duplicate.stderr)
		self.assertIn('--session may only be specified once', duplicate.stderr)

	def test_cli_reads_selected_session_and_leaves_files_untouched(self) -> None:
		manifest = self._manifest
		foreign = create_document_session(self._sessions / uuid4().hex)
		current = self._sessions / CURRENT_FILE
		current.write_bytes((foreign.session_root / SESSION_FILE).read_bytes())
		metadata = manifest.session_root / SESSION_FILE
		paths = (current, metadata, manifest.path, manifest.receipt_folder)
		before = [path.stat().st_mtime_ns for path in paths]
		self.assertEqual({
			'session_id': manifest.session_id, 'count': 0, 'receipts': [],
		}, self._read_cli())
		self.assertEqual(before, [path.stat().st_mtime_ns for path in paths])

	def test_cli_reports_missing_named_session(self) -> None:
		result = self._cli('--session', uuid4().hex)
		self.assertEqual(1, result.returncode, result.stdout + result.stderr)
		self.assertIn('No fman UI session', json.loads(result.stdout)['error'])


class DocumentEnterRoutingTest(_DocumentSessionCase):
	def _enter(self, mode: str) -> object:
		return _run_isolated_core(self._manifest.session_root, '_core_enter', mode)

	def test_default_enter_places_cursor_without_selection_or_new_receipt(self) -> None:
		self._enter('open')
		before = self._read_cli()
		self.assertEqual(1, before['count'])
		entry = self._manifest.entries[0]
		self.assertEqual({
			'path': str(entry.path.parent),
			'cursor': str(entry.path),
			'selection': [],
			'commands': [],
		}, self._enter('default'))
		self.assertEqual(before, self._read_cli())

	def test_open_enter_delivers_the_exact_document_to_the_receiver(self) -> None:
		entry = self._manifest.entries[0]
		known_ids = {receipt['id'] for receipt in self._read_cli()['receipts']}
		for _ in range(2):
			self.assertEqual({
				'path': str(self._manifest.corpus.parent),
				'cursor': None,
				'selection': [],
				'commands': ['open_file'],
			}, self._enter('open'))
			snapshot = self._read_cli()
			current_ids = {receipt['id'] for receipt in snapshot['receipts']}
			self.assertTrue(known_ids <= current_ids)
			event_id, = current_ids - known_ids
			receipt, = [item for item in snapshot['receipts'] if item['id'] == event_id]
			self.assertEqual(str(entry.path), receipt['path'])
			self.assertEqual(entry.size, receipt['size'])
			self.assertEqual(entry.sha256, receipt['sha256'])
			known_ids = current_ids


class DocumentBackgroundSearchTest(TestCase):
	def setUp(self) -> None:
		self._root = Path(self.enterContext(TemporaryDirectory())).resolve()
		(self._root / 'left').mkdir()

	def test_searches_each_generated_format_only_when_enabled(self) -> None:
		manifest = make_document_fixtures(self._root)
		markers = [entry.marker for entry in manifest.entries]
		control = manifest.entries[-1]
		control_hit = [str(control.path), 1, control.snippet]
		self.assertEqual([[] for _ in markers[:-1]] + [[control_hit]],
			_run_isolated_core(self._root, '_core_search', 'disabled', *markers))
		self.assertEqual([
			[[str(entry.path), None, entry.snippet]] for entry in manifest.entries[:-1]
		] + [[control_hit]], _run_isolated_core(
			self._root, '_core_search', 'enabled', *markers))

	def test_latest_query_replaces_in_flight_pdf_hits_and_absent_query_finishes(
		self,
	) -> None:
		manifest = make_document_fixtures(self._root, pdf_count=256)
		final = manifest.entries[-1]
		self.assertEqual({
			'latest': [[str(final.path), None, final.snippet]],
			'absent': [], 'files_read': len(manifest.entries),
		}, _run_isolated_core(self._root, '_core_search', 'supersede',
			'fmanbatchneedle', final.marker, 'fmanabsentneedle'))


def _core_search(session_root: str, mode: str, *queries: str) -> None:
	from core.content_search import ContentSearch
	from core.file_mention_index import FileMentionIndex

	index = FileMentionIndex(str(Path(session_root) / 'left'), frozenset())
	search = ContentSearch(index) if mode == 'disabled' else ContentSearch(
		index, documents=True)
	done = Event()
	search.set_refresh(lambda: search.done and done.set())
	index.start()

	def collect(query: str) -> list[tuple[str, int | None, str]]:
		if not done.wait(_SCAN_WAIT_SECONDS):
			raise AssertionError(f'Search for {query!r} did not finish')
		done.clear()
		return [(hit.path, hit.line_number, hit.text) for hit in search.snapshot()]

	def run(query: str) -> list[tuple[str, int | None, str]]:
		search.search(query)
		return collect(query)

	try:
		if mode == 'supersede':
			old, latest, absent = queries
			with _pause_pdf_scan(search, old):
				search.search(latest)
			latest_hits = collect(latest)
			print(json.dumps({'latest': latest_hits, 'absent': run(absent),
				'files_read': search.files_read}))
		else:
			print(json.dumps([run(query) for query in queries]))
	finally:
		search.stop()
		index.stop()


@contextmanager
def _pause_pdf_scan(search: 'ContentSearch', query: str) -> Iterator[None]:
	from core.content_search import document_lines

	paused = Event()
	resume = Event()

	def extract(path: str) -> Iterator[str]:
		# Hold the worker only after it has published a real hit for the old query.
		if not paused.is_set() and Path(path).suffix == '.pdf' and search.snapshot():
			paused.set()
			resume.wait(2 * _SCAN_WAIT_SECONDS)
		return document_lines(path)

	with patch('core.content_search.document_lines', side_effect=extract):
		search.search(query)
		try:
			if not paused.wait(_SCAN_WAIT_SECONDS):
				raise AssertionError('The PDF scan did not publish an in-flight hit')
			yield
		finally:
			resume.set()


def _core_enter(session_root: str, mode: str) -> None:
	import fman
	from core import file_type_actions
	from core.commands import content_search, opening
	from core.content_search import ContentHit
	from core.document_text import SEARCH_DOCUMENTS_ENTER_SETTING
	from core.tests.commands import FakePane, FakeSearch
	from fman.impl.plugins.config import Config
	from fman.url import as_human_readable, as_url

	root = Path(session_root)
	manifest = json.loads((root / MANIFEST_NAME).read_bytes())
	entry = manifest['entries'][0]
	path = Path(entry['path'])
	hit = ContentHit(str(path), str(path.relative_to(path.parent.parent)), None,
		entry['snippet'], [])

	class Pane(FakePane):
		def get_path(self) -> str:
			return self.path

		def set_path(self, url: str, callback) -> None:
			self.path = url
			callback()

		def place_cursor_at(self, url: str) -> None:
			self._url = url

		def get_selected_files(self) -> list[str]:
			return self.selection

		def run_command(self, name: str, args: dict) -> None:
			super().run_command(name, args)
			if name != 'open_file':
				raise AssertionError(f'Unexpected pane command {name!r}')
			opening.OpenFile(self)(**args)

	pane = Pane()
	pane.path = as_url(path.parent.parent)
	pane.selection = []
	settings = root.joinpath('profile', *CORE_SETTINGS_PATH)
	settings.write_text(json.dumps({SEARCH_DOCUMENTS_ENTER_SETTING: mode}
		if mode == 'open' else {}), encoding='utf-8')
	config = Config(fman.PLATFORM)
	config.add_dir(str(settings.parent))

	def accept_first_result(get_items, *, query: str, **_):
		row, = get_items(query)
		return query, row.value

	def receive(args: list[str]) -> subprocess.CompletedProcess[str]:
		return subprocess.run(args, capture_output=True, check=True,
			encoding='utf-8', timeout=5)

	with (
		patch.object(fman, '_get_plugin_support', return_value=config),
		patch.object(content_search, 'FileMentionIndex', autospec=True),
		patch.object(content_search, 'ContentSearch',
			return_value=FakeSearch([hit], done=True)),
		patch.object(content_search, 'show_quicksearch',
			side_effect=accept_first_result),
		patch.object(file_type_actions, 'Popen', side_effect=receive),
		patch.object(opening, '_open_local_files',
			side_effect=AssertionError('The fixture must use its private receiver.')),
	):
		content_search.SearchFileContents(pane)(query='#' + entry['marker'])
	cursor = pane.get_file_under_cursor()
	print(json.dumps({
		'path': as_human_readable(pane.get_path()),
		'cursor': as_human_readable(cursor) if cursor is not None else None,
		'selection': pane.get_selected_files(),
		'commands': pane.commands_run,
	}))
