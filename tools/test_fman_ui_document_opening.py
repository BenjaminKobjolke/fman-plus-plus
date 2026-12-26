"""Verify exact-file delivery to the disposable document receiver."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from document_fixture_models import (
	DocumentFixtureManifest, DocumentOpenReceiptsJson, RECEIPT_FOLDER,
)
from document_fixtures import install_document_fixtures
from document_open_receipts import read_document_open_receipts
from session_reaper import SESSION_FILE

_RECEIVER = Path(__file__).resolve().with_name('fman_ui') / 'document_test_app.py'


def create_document_session(root: Path) -> DocumentFixtureManifest:
	(root / 'profile').mkdir(parents=True)
	(root / 'left').mkdir()
	manifest = install_document_fixtures(root, 0)
	(root / SESSION_FILE).write_text(json.dumps({
		'session_id': manifest.session_id,
		'profile': str(manifest.session_root / 'profile'),
		'document_fixtures': manifest.to_launch_dict(),
	}), encoding='utf-8')
	return manifest


class DocumentOpeningTest(TestCase):
	def setUp(self) -> None:
		temp = self.enterContext(TemporaryDirectory(prefix="fman test's "))
		self._root = Path(temp).resolve()
		self._manifest = self._make_session()
		self._session = self._manifest.session_root
		self._entry = self._manifest.entries[0]
		self._folder = self._session / RECEIPT_FOLDER

	def _make_session(self) -> DocumentFixtureManifest:
		return create_document_session(self._root / uuid4().hex)

	def _read(self) -> DocumentOpenReceiptsJson:
		return read_document_open_receipts(self._root, self._session.name).to_dict()

	def _run_receiver(self, path: Path) -> subprocess.CompletedProcess[str]:
		return subprocess.run([
			sys.executable, str(_RECEIVER), '--session-root', str(self._session),
			str(path),
		], capture_output=True, encoding='utf-8', timeout=5)

	def _assert_refused(self, path: Path, message: str) -> None:
		result = self._run_receiver(path)
		self.assertEqual(2, result.returncode, result.stderr)
		self.assertIn(message, result.stderr)
		self.assertEqual([], list(self._folder.glob('*.json')))

	def test_two_real_invocations_record_the_exact_file(self) -> None:
		previous = set()
		for _ in range(2):
			result = self._run_receiver(self._entry.path)
			self.assertEqual(0, result.returncode, result.stderr)
			current = set(self._folder.iterdir())
			self.assertTrue(previous <= current)
			receipt, = current - previous
			record = json.loads(receipt.read_bytes())
			self.assertRegex(record['id'], '^[0-9a-f]{32}$')
			self.assertEqual(receipt.stem, record['id'])
			self.assertEqual(self._session.name, record['session_id'])
			self.assertEqual(str(self._entry.path), record['path'])
			self.assertEqual(self._entry.size, record['size'])
			self.assertEqual(self._entry.sha256, record['sha256'])
			self.assertEqual(timezone.utc.utcoffset(None),
				datetime.fromisoformat(record['received_at']).utcoffset())
			previous = current
		snapshot = self._read()
		self.assertEqual(self._session.name, snapshot['session_id'])
		self.assertEqual(2, snapshot['count'])
		self.assertCountEqual(
			[json.loads(receipt.read_bytes()) for receipt in previous],
			snapshot['receipts'])

	def test_rejects_changed_size_and_same_size_changed_bytes(self) -> None:
		path = self._entry.path
		original = path.read_bytes()
		path.write_bytes(original + b'!')
		self._assert_refused(path, 'size changed')
		path.write_bytes(b'!' + original[1:])
		self._assert_refused(path, 'content changed')

	def test_rejects_files_and_manifest_from_a_foreign_session(self) -> None:
		foreign = self._make_session()
		self._assert_refused(foreign.entries[0].path, 'accepts only regular files in')
		self._manifest.path.write_bytes(foreign.path.read_bytes())
		self._assert_refused(self._entry.path, 'belongs to another session')

	def test_rejects_foreign_session_profile(self) -> None:
		foreign = self._make_session()
		(self._session / SESSION_FILE).write_text(json.dumps({
			'session_id': self._session.name,
			'profile': str(foreign.session_root / 'profile'),
		}), encoding='utf-8')
		self._assert_refused(self._entry.path, 'requires its own session')

	def test_rejects_identical_bytes_at_an_unlisted_path(self) -> None:
		unlisted = self._manifest.corpus / 'unlisted document.docx'
		unlisted.write_bytes(self._entry.path.read_bytes())
		self._assert_refused(unlisted, 'accepts only manifested files')

	def test_rejects_malformed_manifests(self) -> None:
		path = self._manifest.path
		path.write_text('{', encoding='utf-8')
		self._assert_refused(self._entry.path, 'Expecting property name')
		manifest = self._manifest.to_dict()
		path.write_text(json.dumps({**manifest, 'entries': {}}), encoding='utf-8')
		self._assert_refused(self._entry.path, 'needs an entry list')
		path.write_text(json.dumps({**manifest, 'entries': [
			{'path': str(self._entry.path), 'size': self._entry.size},
		]}), encoding='utf-8')
		self._assert_refused(self._entry.path, 'sha256')

	def test_rejects_link_to_a_manifested_file(self) -> None:
		link = self._manifest.corpus / 'alias.docx'
		try:
			link.symlink_to(self._entry.path)
		except OSError as error:
			if getattr(error, 'winerror', None) != 1314:
				raise
			self.skipTest('Windows account cannot create symbolic links')
		self._assert_refused(link, 'refuses linked files')

	@skipUnless(os.name == 'nt', 'Windows junctions')
	def test_rejects_receipt_folder_junction(self) -> None:
		outside = self._root / 'outside session'
		outside.mkdir()
		self._folder.rmdir()
		subprocess.run(['cmd', '/d', '/c', 'mklink', '/J',
			str(self._folder), str(outside)], capture_output=True, check=True,
			timeout=5)
		self._assert_refused(self._entry.path, 'receipt folder must be local')
		self.assertEqual([], list(outside.iterdir()))

	def test_readout_requires_an_existing_opted_in_session(self) -> None:
		self.assertEqual({
			'session_id': self._session.name, 'count': 0, 'receipts': [],
		}, self._read())
		metadata_path = self._session / SESSION_FILE
		metadata = json.loads(metadata_path.read_bytes())
		del metadata['document_fixtures']
		metadata_path.write_text(json.dumps(metadata), encoding='utf-8')
		with self.assertRaisesRegex(RuntimeError, 'not enabled'):
			self._read()
		metadata_path.unlink()
		with self.assertRaisesRegex(RuntimeError, 'No fman UI session'):
			self._read()

	def test_readout_rejects_foreign_metadata_and_manifest(self) -> None:
		foreign = self._make_session()
		metadata_path = self._session / SESSION_FILE
		metadata = json.loads(metadata_path.read_bytes())
		alien_path = foreign.session_root / SESSION_FILE
		metadata_path.write_bytes(alien_path.read_bytes())
		with self.assertRaisesRegex(ValueError, 'session metadata'):
			self._read()
		metadata['document_fixtures'] = foreign.to_launch_dict()
		metadata_path.write_text(json.dumps(metadata), encoding='utf-8')
		with self.assertRaisesRegex(ValueError, 'session metadata'):
			self._read()
		metadata['document_fixtures'] = self._manifest.to_launch_dict()
		metadata_path.write_text(json.dumps(metadata), encoding='utf-8')
		self._manifest.path.write_bytes(foreign.path.read_bytes())
		with self.assertRaisesRegex(ValueError, 'manifest'):
			self._read()

	def test_readout_rejects_malformed_manifest(self) -> None:
		manifest = self._manifest.to_dict()
		for bad_manifest in ('{', '[]', json.dumps({**manifest, 'entries': {}}),
				json.dumps({**manifest, 'batch_count': True}),
				json.dumps({**manifest, 'entries': [
					manifest['entries'][0]] * len(manifest['entries'])})):
			with self.subTest(manifest=bad_manifest[:40]):
				self._manifest.path.write_text(bad_manifest, encoding='utf-8')
				with self.assertRaisesRegex(ValueError, 'manifest'):
					self._read()

	def _receipt(self) -> tuple[Path, dict]:
		path = self._folder / (uuid4().hex + '.json')
		return path, {
			'id': path.stem,
			'session_id': self._session.name,
			'path': str(self._entry.path),
			'size': self._entry.size,
			'sha256': self._entry.sha256,
			'received_at': datetime.now(timezone.utc).isoformat(),
		}

	def test_readout_rejects_foreign_and_unlisted_receipts(self) -> None:
		foreign = self._make_session()
		unlisted = self._manifest.corpus / 'unlisted.docx'
		unlisted.write_bytes(self._entry.path.read_bytes())
		receipt, record = self._receipt()
		for updates in (
			{'session_id': foreign.session_id},
			{'path': str(foreign.entries[0].path)},
			{'path': str(unlisted)},
			{'size': self._entry.size + 1},
			{'sha256': '0' * 64},
		):
			with self.subTest(updates=updates):
				receipt.write_text(json.dumps({**record, **updates}), encoding='utf-8')
				with self.assertRaisesRegex(ValueError, 'receipt'):
					self._read()

	def test_readout_rejects_malformed_receipts(self) -> None:
		receipt, record = self._receipt()
		for bad_record in ('{', '[]', json.dumps({**record, 'size': True}),
			json.dumps({**record, 'id': uuid4().hex}),
			json.dumps({**record, 'received_at': '2026-01-01T10:00:00'}),
			json.dumps({**record, 'received_at': '2026-01-01T10:00:00+01:00'})):
			with self.subTest(receipt=bad_record):
				receipt.write_text(bad_record, encoding='utf-8')
				with self.assertRaisesRegex(ValueError, 'receipt'):
					self._read()

	def test_readout_rejects_linked_receipt_and_fixture(self) -> None:
		receipt, record = self._receipt()
		target = self._folder / 'target'
		target.write_text(json.dumps(record), encoding='utf-8')
		try:
			receipt.symlink_to(target)
		except OSError as error:
			if getattr(error, 'winerror', None) != 1314:
				raise
			self.skipTest('Windows account cannot create symbolic links')
		with self.assertRaisesRegex(ValueError, 'refuses linked files'):
			self._read()
		receipt.unlink()
		receipt.write_bytes(target.read_bytes())
		fixture = self._entry.path
		original = fixture.with_name('original.docx')
		fixture.rename(original)
		fixture.symlink_to(original)
		with self.assertRaisesRegex(ValueError, 'refuses linked files'):
			self._read()

	@skipUnless(os.name == 'nt', 'Windows junctions')
	def test_readout_rejects_junction_to_receipts_inside_session(self) -> None:
		outside = self._session / 'other receipts'
		self._folder.rename(outside)
		subprocess.run(['cmd', '/d', '/c', 'mklink', '/J',
			str(self._folder), str(outside)], capture_output=True, check=True,
			timeout=5)
		with self.assertRaisesRegex(ValueError, 'receipt folder'):
			self._read()

	def test_readout_count_limit_reports_overflow(self) -> None:
		for _ in range(100):
			receipt, record = self._receipt()
			receipt.write_text(json.dumps(record), encoding='utf-8')
		(self._folder / '.atomic-write-in-progress.tmp').touch()
		self.assertEqual(100, self._read()['count'])
		receipt, record = self._receipt()
		receipt.write_text(json.dumps(record), encoding='utf-8')
		with self.assertRaisesRegex(ValueError, '100'):
			self._read()

	def test_readout_byte_limit_reports_overflow(self) -> None:
		receipt, record = self._receipt()
		data = json.dumps(record).encode('utf-8').ljust(16 * 1024, b' ')
		receipt.write_bytes(data)
		self.assertEqual([record], self._read()['receipts'])
		receipt.write_bytes(data + b' ')
		with self.assertRaisesRegex(ValueError, '16 KiB'):
			self._read()
