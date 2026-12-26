"""Record delivery of one unchanged document from an isolated UI session."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import uuid

from atomic_files import write_json_atomic
from document_fixture_models import (
	MANIFEST_NAME, MAX_FIXTURE_BYTES, RECEIPT_FOLDER,
)
from guards import regular_file_inside
from session_reaper import SESSION_FILE


def record_open(session_root: Path, requested_file: Path) -> None:
	root = session_root.resolve(strict=True)
	session_path = regular_file_inside(root / SESSION_FILE, root, 'Document app')
	session = json.loads(session_path.read_text(encoding='utf-8'))
	if session['session_id'] != root.name or Path(
		session['profile']
	).resolve(strict=True) != root / 'profile':
		raise ValueError('The document app requires its own session.')
	manifest_path = regular_file_inside(root / MANIFEST_NAME, root, 'Document app')
	manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
	if manifest['session_id'] != session['session_id']:
		raise ValueError('The document manifest belongs to another session.')
	corpus = root / 'left' / 'documents'
	if corpus.resolve(strict=True) != corpus:
		raise ValueError('The document corpus must be local to this session.')
	requested = regular_file_inside(requested_file, corpus, 'Document app')
	entries = manifest['entries']
	if not isinstance(entries, list):
		raise ValueError('The document manifest needs an entry list.')
	entry = next((item for item in entries if isinstance(item, dict)
		and item.get('path') == str(requested)), None)
	if entry is None:
		raise ValueError('The document app accepts only manifested files.')
	size = requested.stat().st_size
	if size > MAX_FIXTURE_BYTES or size != entry['size']:
		raise ValueError('The document fixture size changed.')
	with requested.open('rb') as stream:
		digest = hashlib.file_digest(stream, 'sha256').hexdigest()
	if digest != entry['sha256']:
		raise ValueError('The document fixture content changed.')
	receipts = root / RECEIPT_FOLDER
	if receipts.exists() and receipts.resolve(strict=True) != receipts:
		raise ValueError('The receipt folder must be local to this session.')
	event_id = uuid.uuid4().hex
	write_json_atomic(receipts / (event_id + '.json'), {
		'id': event_id,
		'session_id': session['session_id'],
		'path': str(requested),
		'size': size,
		'sha256': digest,
		'received_at': datetime.now(timezone.utc).isoformat(),
	})


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser()
	parser.add_argument('--session-root', required=True, type=Path)
	parser.add_argument('file', type=Path)
	args = parser.parse_args(argv)
	try:
		record_open(args.session_root, args.file)
	except (OSError, ValueError, KeyError, TypeError) as error:
		parser.error(str(error))
	return 0


if __name__ == '__main__':
	raise SystemExit(main())
