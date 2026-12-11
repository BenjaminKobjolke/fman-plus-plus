"""Read-only file checks for copy, move and extract validations.

Every file read is fenced to the temporary automation session folder.
"""

from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
import hashlib
import zipfile
from urllib.parse import urlsplit
from urllib.request import url2pathname

from guards import regular_file_inside

DEFAULT_PREVIEW_BYTES = 4096
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class ArchiveMember:
	name: str
	size: int
	sha256: str
	matches: bool


@dataclass(frozen=True)
class FileContents:
	path: str
	size: int
	sha256: str
	text: str
	truncated: bool
	archive_member: ArchiveMember | None


def _digest(stream, preview_bytes=0) -> tuple[int, str, bytes]:
	digest = hashlib.sha256()
	preview = bytearray()
	size = 0
	while chunk := stream.read(_CHUNK):
		digest.update(chunk)
		size += len(chunk)
		if len(preview) < preview_bytes:
			preview.extend(chunk[:preview_bytes - len(preview)])
	return size, digest.hexdigest(), bytes(preview)


def _archive_member(
	session: dict, name: str, size: int, sha256: str,
) -> ArchiveMember | None:
	archive_path = session.get('archive')
	if not isinstance(archive_path, str) or not Path(archive_path).is_file():
		return None
	with zipfile.ZipFile(archive_path) as archive:
		info = next((entry for entry in archive.infolist()
			if not entry.is_dir() and PurePosixPath(entry.filename).name == name), None)
		if info is None:
			return None
		with archive.open(info) as stream:
			member_size, member_hash, _ = _digest(stream)
	return ArchiveMember(info.filename, member_size, member_hash,
		member_size == size and member_hash == sha256)


def resolve_file_url(state, pane_index, file_name):
	base = pane_path(state, pane_index)
	scheme, separator, path = base.partition('://')
	if separator:
		base = scheme + '://' + path.rstrip('/')
		if path:
			base += '/'
	else:
		base = base.rstrip('/') + '/'
	if not urlsplit(file_name).scheme:
		file_name = base + file_name
	return pane_index, file_name


def pane_path(state, pane_index):
	if pane_index < 0 or pane_index >= len(state['panes']):
		raise RuntimeError('Pane index is out of range.')
	return state['panes'][pane_index]['path']


def resolve_file(
	file: str, session: dict, state: dict | None, pane_index: int = 0,
) -> Path:
	requested = Path(file)
	if requested.is_absolute():
		return requested
	if state is None:
		raise ValueError('file-contents needs pane state for a relative file name.')
	_, file_url = resolve_file_url(state, pane_index, file)
	parsed = urlsplit(file_url)
	if parsed.scheme.casefold() != 'file':
		raise ValueError('file-contents reads only files in regular folders; '
			'pass a path or a pane outside the archive.')
	return Path(url2pathname(parsed.path))


def read_file_contents(
	path: Path | str, session: dict, preview_bytes: int,
) -> FileContents:
	path = regular_file_inside(
		path, Path(session['profile']).parent, 'file-contents')
	with path.open('rb') as stream:
		size, sha256, preview = _digest(stream, preview_bytes)
	name = path.name
	return FileContents(
		str(path), size, sha256, preview.decode('utf-8', errors='replace'),
		size > preview_bytes, _archive_member(session, name, size, sha256),
	)


def run_file_contents(args, session: dict, get_state) -> dict:
	if args.bytes < 1:
		raise ValueError('--bytes must be at least 1.')
	state = None if Path(args.file).is_absolute() else get_state()
	path = resolve_file(args.file, session, state, args.pane)
	return asdict(read_file_contents(path, session, args.bytes))
