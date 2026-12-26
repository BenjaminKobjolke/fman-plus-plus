"""Build a searchable document corpus inside a disposable UI driver session."""

import json
from pathlib import Path

from atomic_files import write_json_atomic, write_text_atomic
from document_fixture_models import (
	CORPUS_PATH, MAX_DOCUMENT_PDFS, DocumentFixture, DocumentFixtureManifest,
)
from document_office_fixtures import write_docx, write_odt, write_pptx, write_xlsx
from document_pdf_fixtures import make_pdf_batch, write_pdf
from fixtures import CORE_SETTINGS_PATH
from test_editor import editor_python

_SAMPLES = (
	('word.docx', 'fmanwordneedle', 'Word', write_docx),
	('sheet.xlsx', 'fmanexcelneedle', 'Excel', write_xlsx),
	('slides.pptx', 'fmanpptneedle', 'PowerPoint', write_pptx),
	('text.odt', 'fmanodtneedle', 'OpenDocument', write_odt),
	('selectable.pdf', 'fmanpdfneedle', 'PDF', write_pdf),
)
_FILE_TYPE_ACTIONS_PATH = Path(*CORE_SETTINGS_PATH).with_name('File Type Actions.json')


def make_document_fixtures(
	session_root: Path, pdf_count: int = 0,
) -> DocumentFixtureManifest:
	"""Populate the generated left pane and publish the corpus manifest."""
	if not 0 <= pdf_count <= MAX_DOCUMENT_PDFS:
		raise ValueError(f'--document-pdfs must be between 0 and {MAX_DOCUMENT_PDFS}.')
	root = session_root.resolve(strict=True)
	corpus = root / CORPUS_PATH
	left = corpus.parent
	if left.resolve(strict=True) != left:
		raise ValueError('Document fixtures require a local generated left pane.')
	# A fresh directory keeps a previous run's files out of the new expectations.
	corpus.mkdir()
	entries = []
	for filename, marker, label, write_sample in _SAMPLES:
		path = corpus / filename
		snippet = f'{label} sample contains {marker}.'
		write_sample(path, snippet)
		entries.append(DocumentFixture.from_file(path, marker, snippet))
	control = corpus / 'control.txt'
	marker = 'fmancontrolneedle'
	snippet = f'Plain text sample contains {marker}.'
	write_text_atomic(control, snippet + '\n')
	entries.append(DocumentFixture.from_file(control, marker, snippet))
	entries.extend(make_pdf_batch(corpus, pdf_count))
	manifest = DocumentFixtureManifest(root, tuple(entries), pdf_count)
	write_json_atomic(manifest.path, manifest.to_dict())
	return manifest


def install_document_fixtures(
	session_root: Path, pdf_count: int,
) -> DocumentFixtureManifest:
	"""Prepare the corpus and receiver settings for an opted-in launch."""
	manifest = make_document_fixtures(session_root, pdf_count)
	manifest.receipt_folder.mkdir()
	actions_path = manifest.session_root / 'profile' / _FILE_TYPE_ACTIONS_PATH
	try:
		actions = json.loads(actions_path.read_text(encoding='utf-8'))
	except FileNotFoundError:
		actions = {}
	if not isinstance(actions, dict):
		raise ValueError('File Type Actions.json must contain a JSON object.')
	suffixes = {Path(filename).suffix for filename, *_ in _SAMPLES}
	actions = {suffix: action for suffix, action in actions.items()
		if suffix.lower() not in suffixes}
	receiver = Path(__file__).with_name('document_test_app.py').resolve()
	command = {
		'command_line': [
			editor_python(), str(receiver), '--session-root',
			str(manifest.session_root), '{file}',
		],
	}
	actions.update(dict.fromkeys(sorted(suffixes), command))
	write_json_atomic(actions_path, actions)
	return manifest
