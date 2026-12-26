"""Verify disposable documents against the same extractor that search uses."""

import hashlib
import json
from pathlib import Path
import posixpath
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZIP_STORED, ZipFile

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
import restart
import session_reaper
from document_fixture_models import CORPUS_PATH, MANIFEST_NAME, RECEIPT_FOLDER
from document_fixtures import make_document_fixtures
from fixtures import CORE_SETTINGS_PATH
from parser import parser
from test_editor import editor_python
from test_fman_ui_cleanup_stages import without_real_recycle_bin

_CORE = (Path(__file__).resolve().parents[1] / 'src' / 'main' / 'resources' /
	'base' / 'Plugins' / 'Core' / 'core')
# Load the extractor without importing Core's Qt-dependent plugin initializer.
_document_lines = run_path(str(_CORE / 'document_text.py'))['document_lines']
_MARKERS = {
	'word.docx': 'fmanwordneedle',
	'sheet.xlsx': 'fmanexcelneedle',
	'slides.pptx': 'fmanpptneedle',
	'text.odt': 'fmanodtneedle',
	'selectable.pdf': 'fmanpdfneedle',
	'control.txt': 'fmancontrolneedle',
}
_ROOTS = {
	'word.docx': {'word/document.xml': 'document'},
	'sheet.xlsx': {'xl/workbook.xml': 'workbook',
		'xl/worksheets/sheet1.xml': 'worksheet'},
	'slides.pptx': {'ppt/presentation.xml': 'presentation',
		'ppt/slides/slide1.xml': 'sld',
		'ppt/slideLayouts/slideLayout1.xml': 'sldLayout',
		'ppt/slideMasters/slideMaster1.xml': 'sldMaster',
		'ppt/theme/theme1.xml': 'theme'},
}


class DocumentFixturesTest(TestCase):
	def setUp(self) -> None:
		self._root = Path(self.enterContext(TemporaryDirectory())).resolve()
		self._session = self._make_session('document session')

	def _make_session(self, name: str) -> Path:
		session = self._root / name
		(session / 'left').mkdir(parents=True)
		return session

	def test_office_packages_have_content_types_and_resolvable_relationships(
		self,
	) -> None:
		manifest = make_document_fixtures(self._session)
		for filename, roots in _ROOTS.items():
			with self.subTest(filename=filename), \
				ZipFile(manifest.corpus / filename) as archive:
				self.assertIsNone(archive.testzip())
				self.assertEqual({(1980, 1, 1, 0, 0, 0)},
					{info.date_time for info in archive.infolist()})
				parts = {name: ElementTree.fromstring(archive.read(name))
					for name in archive.namelist()}
				content_types = parts['[Content_Types].xml']
				overrides = {node.attrib['PartName'].lstrip('/')
					for node in content_types.findall('{*}Override')}
				self.assertEqual(set(roots), overrides)
				self.assertIn('_rels/.rels', parts)
				targets = set()
				for name, part in parts.items():
					if name.endswith('.rels'):
						parent = posixpath.dirname(posixpath.dirname(name))
						for relationship in part.findall('{*}Relationship'):
							targets.add(posixpath.normpath(posixpath.join(
								parent, relationship.attrib['Target'])))
				self.assertEqual(set(roots), targets)
				for name, tag in roots.items():
					self.assertEqual(tag, parts[name].tag.rsplit('}', 1)[-1])

	def test_odt_has_first_uncompressed_mimetype_and_manifest(self) -> None:
		manifest = make_document_fixtures(self._session)
		mime = 'application/vnd.oasis.opendocument.text'
		with ZipFile(manifest.corpus / 'text.odt') as archive:
			first = archive.infolist()[0]
			self.assertEqual(('mimetype', ZIP_STORED),
				(first.filename, first.compress_type))
			self.assertEqual(mime.encode('ascii'), archive.read(first))
			package = ElementTree.fromstring(archive.read('META-INF/manifest.xml'))
			ns = '{urn:oasis:names:tc:opendocument:xmlns:manifest:1.0}'
			self.assertEqual({'/': mime, 'content.xml': 'text/xml'}, {
				entry.attrib[ns + 'full-path']: entry.attrib[ns + 'media-type']
				for entry in package
			})
			self.assertEqual('document-content', ElementTree.fromstring(
				archive.read('content.xml')).tag.rsplit('}', 1)[-1])

	def test_manifest_matches_actual_content_and_stays_outside_search(self) -> None:
		manifest = make_document_fixtures(self._session)
		path = self._session / 'document_fixtures.json'
		data = json.loads(path.read_text(encoding='utf-8'))
		corpus = self._session / 'left' / 'documents'
		self.assertEqual(corpus, manifest.corpus)
		self.assertEqual(manifest.to_dict(), data)
		self.assertEqual(str(corpus), data['corpus'])
		self.assertEqual(self._session.name, data['session_id'])
		self.assertEqual(0, data['batch_count'])
		self.assertFalse(path.is_relative_to(self._session / 'left'))
		self.assertEqual(set(_MARKERS), {file.name for file in corpus.iterdir()})
		self.assertEqual(len(_MARKERS), len(data['entries']))
		for entry in data['entries']:
			file = Path(entry['path'])
			with self.subTest(file=file.name):
				self.assertEqual(corpus, file.parent)
				self.assertEqual(_MARKERS[file.name], entry['marker'])
				self.assertNotIn(entry['marker'], file.name)
				content = file.read_bytes()
				self.assertEqual(len(content), entry['size'])
				self.assertEqual(hashlib.sha256(content).hexdigest(), entry['sha256'])
				lines = (file.read_text(encoding='utf-8').splitlines()
					if file.suffix == '.txt' else list(_document_lines(file)))
				self.assertEqual([entry['snippet']], lines)
				self.assertIn(entry['marker'], lines[0])

	def test_pdf_draws_selectable_text(self) -> None:
		manifest = make_document_fixtures(self._session)
		with PdfReader(manifest.corpus / 'selectable.pdf', strict=True) as pdf:
			page, = pdf.pages
			self.assertIn(_MARKERS['selectable.pdf'], page.extract_text())
			self.assertIn(b'Tj', [op for _, op in page.get_contents().operations])

	def test_regeneration_produces_the_same_bytes_and_expectations(self) -> None:
		first = make_document_fixtures(self._session, 3)
		second = make_document_fixtures(self._make_session('other session'), 3)
		self.assertEqual(first.batch_count, second.batch_count)
		self.assertEqual(len(first.entries), len(second.entries))
		for expected, actual in zip(first.entries, second.entries, strict=True):
			self.assertEqual(expected.path.relative_to(first.corpus),
				actual.path.relative_to(second.corpus))
			self.assertEqual(expected.path.read_bytes(), actual.path.read_bytes())
			self.assertEqual((expected.size, expected.sha256, expected.marker,
				expected.snippet), (actual.size, actual.sha256, actual.marker,
				actual.snippet))

	def test_batch_accepts_maximum_and_gives_each_pdf_its_own_marker(self) -> None:
		manifest = make_document_fixtures(self._session, 2000)
		batch = manifest.corpus / 'pdf-batch'
		entries = [entry for entry in manifest.entries if entry.path.parent == batch]
		self.assertEqual(2000, manifest.batch_count)
		self.assertEqual(2000, len(entries))
		self.assertEqual(2000, len(list(batch.glob('*.pdf'))))
		self.assertEqual(2000, len({entry.marker for entry in entries}))
		for index in (1, 200, 2000):
			with self.subTest(index=index):
				entry = entries[index - 1]
				self.assertEqual(f'fmanbatchneedle{index:04d}', entry.marker)
				self.assertNotIn(entry.marker, entry.path.name)
				self.assertEqual([entry.snippet], list(_document_lines(entry.path)))
				self.assertIn(entry.marker, entry.snippet)

	def test_batch_rejects_out_of_range_counts_before_writing(self) -> None:
		for count in (-1, 2001):
			with self.subTest(count=count), self.assertRaises(ValueError):
				make_document_fixtures(self._session, count)
		self.assertEqual([], list((self._session / 'left').iterdir()))
		self.assertFalse((self._session / 'document_fixtures.json').exists())


class DocumentFixtureLaunchTest(TestCase):
	def setUp(self) -> None:
		root = Path(self.enterContext(TemporaryDirectory())).resolve()
		self._root = root / 'driver sessions'
		self._right = root / 'caller right'
		self._right.mkdir()
		self._sentinel = self._right / 'keep.txt'
		self._sentinel.write_text('caller data', encoding='utf-8')
		self.enterContext(patch.object(fman_ui, '_root', return_value=self._root))
		self.enterContext(patch.object(fman_ui, 'reap_stale', autospec=True))
		self.enterContext(patch.object(fman_ui, 'detached_popen', autospec=True))
		self._start = self.enterContext(patch.object(
			fman_ui, '_start_fman', autospec=True, return_value={'ok': True}))

	def test_parser_accepts_bounds_and_rejects_invalid_counts(self) -> None:
		launch = parser()
		for value, expected in (([], 0), (['--document-pdfs', '0'], 0),
			(['--document-pdfs', '2000'], 2000)):
			with self.subTest(value=value):
				args = launch.parse_args(['launch', '--document-fixtures', *value])
				self.assertTrue(args.document_fixtures)
				self.assertEqual(expected, args.document_pdfs)
		for value in ('-1', '2001', '1.5'):
			with self.subTest(value=value), self.assertRaises(SystemExit):
				launch.parse_args(['launch', '--document-pdfs', value])

	def test_incompatible_flags_fail_before_session_creation(self) -> None:
		for flag in (['--left', str(self._right)], ['--mapped-drive'],
			['--first-start'], ['--demo', '0']):
			with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, flag[0]):
				fman_ui._run(parser().parse_args([
					'launch', '--document-fixtures', *flag]))
		with self.assertRaisesRegex(ValueError, 'requires --document-fixtures'):
			fman_ui._run(parser().parse_args(['launch', '--document-pdfs', '1']))
		self.assertFalse(self._root.exists())
		self.assertEqual([self._sentinel], list(self._right.iterdir()))
		self._start.assert_not_called()

	def test_launch_installs_fixture_before_start_and_keeps_caller_right(self) -> None:
		write_settings = fman_ui.write_launch_settings
		unrelated = {'.png': {'command': 'view_file'}}

		def seed_actions(profile: Path, *args: object) -> Path:
			token = write_settings(profile, *args)
			profile.joinpath(*CORE_SETTINGS_PATH).with_name(
				'File Type Actions.json').write_text(json.dumps({
					**unrelated, '.PDF': {'command': 'view_file'},
				}), encoding='utf-8')
			return token

		def check_start(session: dict, root: Path) -> None:
			fixture = session['document_fixtures']
			saved = json.loads((root / session_reaper.SESSION_FILE).read_bytes())
			manifest = json.loads((root / MANIFEST_NAME).read_bytes())
			self.assertEqual(fixture, saved['document_fixtures'])
			self.assertEqual(str(root / MANIFEST_NAME), fixture['manifest'])
			self.assertEqual(str(root / CORPUS_PATH), fixture['corpus'])
			self.assertEqual(str(root / RECEIPT_FOLDER), fixture['receipt_folder'])
			self.assertEqual(2, fixture['batch_count'])
			self.assertEqual(manifest['entries'][:6], fixture['samples'])
			self.assertEqual(8, len(manifest['entries']))
			settings = Path(session['profile']).joinpath(*CORE_SETTINGS_PATH)
			self.assertEqual({'quicksearch_progress': 'count'},
				json.loads(settings.read_bytes()))
			mappings = json.loads(settings.with_name(
				'File Type Actions.json').read_bytes())
			command = [editor_python(), str(
				Path(fman_ui.__file__).with_name('document_test_app.py')),
				'--session-root', str(root), '{file}']
			self.assertEqual({**unrelated, **{suffix: {'command_line': command}
				for suffix in ('.docx', '.xlsx', '.pptx', '.odt', '.pdf')}}, mappings)

		self._start.side_effect = check_start
		with patch.object(fman_ui, 'write_launch_settings', side_effect=seed_actions):
			session = fman_ui._run(parser().parse_args([
				'launch', '--document-fixtures', '--document-pdfs', '2',
				'--right', str(self._right), '--core-settings',
				'{"quicksearch_progress":"count"}']))
		root = Path(session['profile']).parent
		check_start(session, root)
		self.assertEqual(str(self._right), session['right'])
		self.assertEqual([self._sentinel], list(self._right.iterdir()))
		self.assertEqual('caller data', self._sentinel.read_text(encoding='utf-8'))

	def test_ordinary_launch_has_no_document_artifacts(self) -> None:
		session = fman_ui._run(parser().parse_args(['launch']))
		root = Path(session['profile']).parent
		self.assertNotIn('document_fixtures', session)
		self.assertFalse(any((root / name).exists()
			for name in (CORPUS_PATH, MANIFEST_NAME, RECEIPT_FOLDER)))
		settings = Path(session['profile']).joinpath(*CORE_SETTINGS_PATH)
		self.assertFalse(settings.with_name('File Type Actions.json').exists())

	def test_startup_failure_removes_fixture_and_receipts(self) -> None:
		def fail_start(session: dict, root: Path) -> None:
			self.assertTrue(Path(session['document_fixtures']['manifest']).is_file())
			(root / RECEIPT_FOLDER / 'existing.json').write_text('{}')
			raise RuntimeError('startup failed')

		self._start.side_effect = fail_start
		with self.assertRaisesRegex(RuntimeError, 'startup failed'):
			fman_ui._run(parser().parse_args(['launch', '--document-fixtures']))
		self.assertEqual([], list(self._root.iterdir()))

	def test_restart_keeps_manifest_and_receipt_and_close_removes_them(self) -> None:
		session = fman_ui._run(parser().parse_args(['launch', '--document-fixtures']))
		fixture = session['document_fixtures']
		manifest = Path(fixture['manifest'])
		expected = manifest.read_bytes()
		receipt = Path(fixture['receipt_folder']) / 'existing.json'
		receipt.write_bytes(b'{}')
		selected = ['--session', session['session_id']]
		with patch.object(restart, 'observe_stop', autospec=True):
			fman_ui._run(parser().parse_args(['restart', *selected]))
		self.assertEqual(fixture, self._start.call_args.args[0]['document_fixtures'])
		self.assertEqual(expected, manifest.read_bytes())
		self.assertEqual(b'{}', receipt.read_bytes())
		profile = Path(session['profile'])
		self.assertFalse(profile.joinpath(*CORE_SETTINGS_PATH).exists())
		with without_real_recycle_bin():
			fman_ui._run(parser().parse_args(['close', *selected]))
		self.assertFalse(profile.parent.exists())
