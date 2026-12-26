"""Read validated opening evidence from one explicitly named document session."""

from datetime import datetime, timedelta
from itertools import islice
import json
from pathlib import Path
import re
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISDIR

from document_fixture_models import (
	CORPUS_PATH, MANIFEST_NAME, MAX_DOCUMENT_PDFS, MAX_FIXTURE_BYTES,
	RECEIPT_FOLDER, DocumentFixture, DocumentFixtureManifest,
	DocumentOpenReceipt, DocumentOpenReceipts,
)
from guards import regular_file_inside
from session_reaper import SESSION_FILE
from session_select import MissingSessionMetadata, is_session_id

_OWNER = 'Document receipt readout'
_MAX_RECEIPTS = 100
_MAX_RECEIPT_BYTES = 16 * 1024
_MAX_MANIFEST_BYTES = 16 * 1024 * 1024
_RECEIPT_FILENAME = re.compile(r'[0-9a-f]{32}\.json')
_SHA256 = re.compile(r'[0-9a-f]{64}')


def _require_local_directory(path: Path, label: str) -> None:
	info = path.lstat()
	if (not S_ISDIR(info.st_mode)
			or getattr(info, 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT
			or path.resolve(strict=True) != path):
		raise ValueError(f'The {label} must be a local directory.')


def _read_object(path: Path, limit: int, label: str) -> dict:
	with path.open('rb') as stream:
		raw = stream.read(limit + 1)
	if len(raw) > limit:
		raise ValueError(f'The {label} exceeds {limit // 1024} KiB.')
	try:
		data = json.loads(raw.decode('utf-8'))
	except (ValueError, RecursionError) as error:
		raise ValueError(f'Malformed {label}.') from error
	if not isinstance(data, dict):
		raise ValueError(f'Malformed {label}.')
	return data


def _session_fixture_metadata(root: Path) -> dict:
	path = root / SESSION_FILE
	try:
		_require_local_directory(root, 'session folder')
		path.lstat()
	except FileNotFoundError:
		raise MissingSessionMetadata(root.name) from None
	path = regular_file_inside(path, root, _OWNER)
	session = _read_object(path, _MAX_MANIFEST_BYTES, 'document session metadata')
	if (session.get('session_id') != root.name
			or session.get('profile') != str(root / 'profile')):
		raise ValueError('Invalid document session metadata.')
	fixture = session.get('document_fixtures')
	if fixture is None:
		raise RuntimeError('Document fixtures are not enabled for this session.')
	if not isinstance(fixture, dict):
		raise ValueError('Invalid document session metadata.')
	return fixture


def _manifest_entry(data: object, corpus: Path) -> DocumentFixture:
	if not isinstance(data, dict):
		raise ValueError('Malformed document manifest entry.')
	path_text = data.get('path')
	if not isinstance(path_text, str) or '\x00' in path_text:
		raise ValueError('Malformed document manifest path.')
	path = Path(path_text)
	size, digest = data.get('size'), data.get('sha256')
	marker, snippet = data.get('marker'), data.get('snippet')
	if (str(path) != path_text or not path.is_relative_to(corpus)
			or path == corpus or '..' in path.parts
			or type(size) is not int or not 0 < size <= MAX_FIXTURE_BYTES
			or not isinstance(digest, str) or not _SHA256.fullmatch(digest)
			or not isinstance(marker, str) or not marker
			or not isinstance(snippet, str) or not snippet):
		raise ValueError('Malformed document manifest entry.')
	return DocumentFixture(path, size, digest, marker, snippet)


def _read_manifest(root: Path, fixture: dict) -> DocumentFixtureManifest:
	corpus = root / CORPUS_PATH
	_require_local_directory(corpus, 'document corpus')
	path = regular_file_inside(root / MANIFEST_NAME, root, _OWNER)
	data = _read_object(path, _MAX_MANIFEST_BYTES, 'document manifest')
	batch_count, entries = data.get('batch_count'), data.get('entries')
	if (data.get('session_id') != root.name or data.get('corpus') != str(corpus)
			or type(batch_count) is not int or not 0 <= batch_count <= MAX_DOCUMENT_PDFS
			or not isinstance(entries, list) or len(entries) <= batch_count):
		raise ValueError('Malformed document manifest for this session.')
	manifest = DocumentFixtureManifest(
		root, tuple(_manifest_entry(entry, corpus) for entry in entries), batch_count)
	if len({entry.path for entry in manifest.entries}) != len(entries):
		raise ValueError('The document manifest contains duplicate paths.')
	if (type(fixture.get('batch_count')) is not int
			or any(fixture.get(key) != value
				for key, value in manifest.to_launch_dict().items())):
		raise ValueError('Document session metadata does not match the manifest.')
	return manifest


def _read_receipt(
	path: Path, manifest: DocumentFixtureManifest, entries: dict[str, DocumentFixture],
) -> DocumentOpenReceipt:
	if not _RECEIPT_FILENAME.fullmatch(path.name):
		raise ValueError(f'Malformed document receipt filename: {path.name}.')
	path = regular_file_inside(path, manifest.receipt_folder, _OWNER)
	data = _read_object(path, _MAX_RECEIPT_BYTES, f'document receipt {path.name}')
	document_path = data.get('path')
	entry = entries.get(document_path) if isinstance(document_path, str) else None
	size, received_at = data.get('size'), data.get('received_at')
	if (data.get('id') != path.stem or data.get('session_id') != manifest.session_id
			or entry is None or type(size) is not int or size != entry.size
			or data.get('sha256') != entry.sha256 or not isinstance(received_at, str)):
		raise ValueError(f'Malformed or mismatched document receipt: {path.name}.')
	if regular_file_inside(entry.path, manifest.corpus, _OWNER) != entry.path:
		raise ValueError(f'The document receipt names a linked fixture: {path.name}.')
	try:
		timestamp = datetime.fromisoformat(received_at)
	except ValueError as error:
		raise ValueError(f'Invalid document receipt timestamp: {path.name}.') from error
	if timestamp.utcoffset() != timedelta(0):
		raise ValueError(f'The document receipt timestamp must be UTC: {path.name}.')
	return DocumentOpenReceipt(
		path.stem, manifest.session_id, entry.path, entry.size, entry.sha256, timestamp)


def read_document_open_receipts(
	sessions_root: Path, session_id: str,
) -> DocumentOpenReceipts:
	"""Read a bounded snapshot of published receipts without touching the app."""
	if not is_session_id(session_id):
		raise ValueError(f'Invalid session id {session_id!r}.')
	root = sessions_root.resolve() / session_id
	fixture = _session_fixture_metadata(root)
	manifest = _read_manifest(root, fixture)
	folder = manifest.receipt_folder
	_require_local_directory(folder, 'receipt folder')
	# Atomic publication leaves in-flight files under temporary names.
	paths = sorted(islice(
		(path for path in folder.iterdir() if path.suffix.lower() == '.json'),
		_MAX_RECEIPTS + 1))
	if len(paths) > _MAX_RECEIPTS:
		raise ValueError(f'The session contains more than {_MAX_RECEIPTS} receipts.')
	entries = {str(entry.path): entry for entry in manifest.entries}
	return DocumentOpenReceipts(session_id, tuple(
		_read_receipt(path, manifest, entries) for path in paths))
