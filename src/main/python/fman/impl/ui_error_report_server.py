"""Loopback-only receiver for the opt-in desktop command-error fixture."""

from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import threading
import time
from typing import Any
import uuid

from fman.impl.ui_command_error_names import METADATA_NAME, RECEIPTS_NAME
from fman.impl.util.draining_http_server import DrainingHTTPServer


MAX_REQUEST_BYTES = 128 * 1024
MAX_RECEIPTS = 10
REPORT_PATH = '/api/v1/app-errors'


@dataclass(frozen=True)
class UiErrorReportReceipt:
	session_id: str
	start_id: str
	created_at: str
	report: dict[str, Any]

	def to_dict(self) -> dict[str, Any]:
		return {
			'session_id': self.session_id,
			'start_id': self.start_id,
			'created_at': self.created_at,
			'report': self.report,
		}


@dataclass(frozen=True)
class UiErrorReportSnapshot:
	session_id: str
	start_id: str
	endpoint: str
	receipt_path: str
	receipts: tuple[UiErrorReportReceipt, ...]


def _atomic_json(path: Path, value: Any) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
	try:
		temporary.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
		# Windows denies the replace while another process or thread has the file open.
		for attempts_left in range(19, -1, -1):
			try:
				temporary.replace(path)
				break
			except PermissionError:
				if not attempts_left:
					raise
				time.sleep(.01)
	finally:
		temporary.unlink(missing_ok=True)


def _read_json(path: Path) -> Any:
	"""Read an atomic snapshot, retrying brief Windows file-sharing denials."""
	for attempts_left in range(19, -1, -1):
		try:
			return json.loads(path.read_text(encoding='utf-8'))
		except PermissionError:
			if not attempts_left:
				raise
			time.sleep(.01)


def read_report_snapshot(profile: str | Path) -> UiErrorReportSnapshot:
	profile = Path(profile).resolve()
	metadata_path = profile / 'Local' / METADATA_NAME
	receipts_path = profile / 'Local' / RECEIPTS_NAME
	metadata = _read_json(metadata_path)
	if not isinstance(metadata, dict) or metadata.get('profile') != str(profile):
		raise ValueError('Command-error fixture metadata profile mismatch.')
	if not isinstance(metadata.get('receipt_path'), str) or \
			Path(metadata['receipt_path']).resolve() != receipts_path:
		raise ValueError('Command-error fixture receipt path is invalid.')
	if not isinstance(metadata.get('endpoint'), str) or \
			not metadata['endpoint'].startswith('http://127.0.0.1:'):
		raise ValueError('Command-error fixture endpoint is invalid.')
	data = _read_json(receipts_path)
	if not isinstance(data, dict) or \
			data.get('session_id') != metadata.get('session_id') or \
			data.get('start_id') != metadata.get('start_id'):
		raise ValueError('Command-error fixture receipt snapshot is stale.')
	if not isinstance(data.get('receipts'), list) or \
			len(data['receipts']) > MAX_RECEIPTS:
		raise ValueError('Command-error fixture receipt snapshot is malformed.')
	for item in data['receipts']:
		if not isinstance(item, dict) or \
				item.get('session_id') != metadata.get('session_id') or \
				item.get('start_id') != metadata.get('start_id') or \
				not isinstance(item.get('created_at'), str) or \
				not isinstance(item.get('report'), dict):
			raise ValueError('Command-error fixture receipt record is malformed.')
	receipts = tuple(UiErrorReportReceipt(
		item['session_id'], item['start_id'], item['created_at'], item['report'])
		for item in data['receipts'])
	return UiErrorReportSnapshot(
		metadata['session_id'], metadata['start_id'], metadata['endpoint'],
		str(receipts_path), receipts)


class _ReportHandler(BaseHTTPRequestHandler):
	"""Answer one POST; ``server.owner`` records the accepted report."""

	def log_message(self, _format, *_args):
		return

	def _reply(self, status, message):
		body = message.encode('ascii')
		self.send_response(status)
		self.send_header('Content-Type', 'text/plain; charset=us-ascii')
		self.send_header('Content-Length', str(len(body)))
		self.end_headers()
		self.wfile.write(body)

	def do_POST(self):
		if self.path != REPORT_PATH:
			self._reply(404, 'not found')
			return
		try:
			length = int(self.headers.get('Content-Length', ''))
		except (TypeError, ValueError):
			self._reply(411, 'content length required')
			return
		if length < 1 or length > MAX_REQUEST_BYTES:
			self._reply(413, 'request too large or empty')
			return
		if self.headers.get_content_type() != 'application/json':
			self._reply(415, 'application/json required')
			return
		try:
			report = json.loads(self.rfile.read(length))
		except (UnicodeDecodeError, ValueError):
			self._reply(400, 'invalid json')
			return
		if not isinstance(report, dict) or not all(
				isinstance(key, str) for key in report):
			self._reply(400, 'json object required')
			return
		if not self.server.owner._record(report):
			self._reply(429, 'receipt limit reached')
			return
		self._reply(200, 'accepted')


class UiErrorReportServer:
	"""Accept synthetic report payloads only on an ephemeral IPv4 loopback port."""

	def __init__(self, profile: str | Path, session_id: str) -> None:
		self.profile = Path(profile).resolve()
		self.session_id = session_id
		self.start_id = uuid.uuid4().hex
		self.receipt_path = self.profile / 'Local' / RECEIPTS_NAME
		self.metadata_path = self.profile / 'Local' / METADATA_NAME
		self._receipts = []
		self._lock = threading.Lock()
		self._server = None
		self._thread = None

	@property
	def base_url(self) -> str:
		if self._server is None:
			raise RuntimeError('The local report receiver has not started.')
		return 'http://127.0.0.1:%d' % self._server.server_address[1]

	def start(self) -> 'UiErrorReportServer':
		self.profile.mkdir(parents=True, exist_ok=True)
		self._server = DrainingHTTPServer(('127.0.0.1', 0), _ReportHandler)
		self._server.owner = self
		self._server.daemon_threads = True
		try:
			self._write_snapshots()
			self._thread = threading.Thread(
				target=self._server.serve_forever,
				name='ui-error-report-receiver', daemon=True)
			self._thread.start()
		except Exception:
			self._server.server_close()
			self._server = None
			self._thread = None
			raise
		return self

	def _record(self, report: dict[str, Any]) -> bool:
		with self._lock:
			if len(self._receipts) >= MAX_RECEIPTS:
				return False
			self._receipts.append(UiErrorReportReceipt(
				self.session_id, self.start_id,
				datetime.now(timezone.utc).isoformat(), report))
			self._write_snapshots()
			return True

	def _write_snapshots(self) -> None:
		_atomic_json(self.receipt_path, {
			'session_id': self.session_id, 'start_id': self.start_id,
			'receipts': [receipt.to_dict() for receipt in self._receipts],
		})
		_atomic_json(self.metadata_path, {
			'session_id': self.session_id, 'start_id': self.start_id,
			'profile': str(self.profile), 'endpoint': self.base_url,
			'receipt_path': str(self.receipt_path),
		})

	def read_receipts(self) -> UiErrorReportSnapshot:
		return read_report_snapshot(self.profile)

	def close(self) -> None:
		if self._server is None:
			return
		self._server.shutdown()
		self._server.server_close()
		if self._thread is not None:
			self._thread.join(timeout=2)
		self._server = None
