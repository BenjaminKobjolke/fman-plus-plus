"""Describe the documents and expected observations for one driver session."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import file_digest
from os import fstat
from pathlib import Path
from typing import TypedDict

CORPUS_PATH = Path('left') / 'documents'
MANIFEST_NAME = 'document_fixtures.json'
RECEIPT_FOLDER = 'document_open_receipts'
MAX_FIXTURE_BYTES = 1024 * 1024
MAX_DOCUMENT_PDFS = 2000


class DocumentFixtureJson(TypedDict):
	path: str
	size: int
	sha256: str
	marker: str
	snippet: str


class DocumentFixtureManifestJson(TypedDict):
	session_id: str
	corpus: str
	entries: list[DocumentFixtureJson]
	batch_count: int


class DocumentFixtureLaunchJson(TypedDict):
	manifest: str
	corpus: str
	receipt_folder: str
	samples: list[DocumentFixtureJson]
	batch_count: int


class DocumentOpenReceiptJson(TypedDict):
	id: str
	session_id: str
	path: str
	size: int
	sha256: str
	received_at: str


class DocumentOpenReceiptsJson(TypedDict):
	session_id: str
	count: int
	receipts: list[DocumentOpenReceiptJson]


@dataclass(frozen=True)
class DocumentFixture:
	path: Path
	size: int
	sha256: str
	marker: str
	snippet: str

	@classmethod
	def from_file(cls, path: Path, marker: str, snippet: str) -> 'DocumentFixture':
		with path.open('rb') as stream:
			size = fstat(stream.fileno()).st_size
			if size > MAX_FIXTURE_BYTES:
				raise ValueError(
					f'Document fixture exceeds its size limit: {path.name}')
			digest = file_digest(stream, 'sha256').hexdigest()
		return cls(path, size, digest, marker, snippet)

	def to_dict(self) -> DocumentFixtureJson:
		return {
			'path': str(self.path),
			'size': self.size,
			'sha256': self.sha256,
			'marker': self.marker,
			'snippet': self.snippet,
		}


@dataclass(frozen=True)
class DocumentFixtureManifest:
	session_root: Path
	entries: tuple[DocumentFixture, ...]
	batch_count: int

	@property
	def session_id(self) -> str:
		return self.session_root.name

	@property
	def corpus(self) -> Path:
		return self.session_root / CORPUS_PATH

	@property
	def path(self) -> Path:
		return self.session_root / MANIFEST_NAME

	@property
	def receipt_folder(self) -> Path:
		return self.session_root / RECEIPT_FOLDER

	def to_launch_dict(self) -> DocumentFixtureLaunchJson:
		sample_count = len(self.entries) - self.batch_count
		return {
			'manifest': str(self.path),
			'corpus': str(self.corpus),
			'receipt_folder': str(self.receipt_folder),
			'samples': [entry.to_dict() for entry in self.entries[:sample_count]],
			'batch_count': self.batch_count,
		}

	def to_dict(self) -> DocumentFixtureManifestJson:
		return {
			'session_id': self.session_id,
			'corpus': str(self.corpus),
			'entries': [entry.to_dict() for entry in self.entries],
			'batch_count': self.batch_count,
		}


@dataclass(frozen=True)
class DocumentOpenReceipt:
	id: str
	session_id: str
	path: Path
	size: int
	sha256: str
	received_at: datetime

	def to_dict(self) -> DocumentOpenReceiptJson:
		return {
			'id': self.id,
			'session_id': self.session_id,
			'path': str(self.path),
			'size': self.size,
			'sha256': self.sha256,
			'received_at': self.received_at.isoformat(),
		}


@dataclass(frozen=True)
class DocumentOpenReceipts:
	session_id: str
	receipts: tuple[DocumentOpenReceipt, ...]

	def to_dict(self) -> DocumentOpenReceiptsJson:
		return {
			'session_id': self.session_id,
			'count': len(self.receipts),
			'receipts': [receipt.to_dict() for receipt in self.receipts],
		}
