"""Private file protocol shared by the driver and its staged DemoAccount plugin."""

from dataclasses import dataclass, field, fields
from enum import Enum
import json
from pathlib import Path
from typing import NoReturn, TypeGuard, TypeVar
from uuid import UUID


SYNC_PROFILE_ENV = 'FMAN_UI_SYNC_PROFILE'
MANUAL_SYNC_PROFILE_ENV = 'FMAN_MANUAL_SYNC_PROFILE'
KEYRING_BACKEND_ENV = 'PYTHON_KEYRING_BACKEND'
NULL_KEYRING_BACKEND = 'keyring.backends.null.Keyring'
SYNC_PLUGIN_DIRECTORY = Path('Plugins') / 'User' / 'DemoAccount' / 'demo_account'
SYNC_DIRECTORY = Path('Local') / 'SyncFixture'
SYNC_OWNERSHIP_FILE = 'owner.json'
SYNC_CONTROL_FILE = 'control.json'
SYNC_STATE_FILE = 'state.json'
SYNC_DOCUMENTS_FILE = 'documents.json'
PREPARE_SYNC_FIXTURE_COMMAND = 'prepare_sync_fixture'
SETTINGS_PREFIX = '/api/v1/settings/'
PLUGIN_LIST_PATH = '/api/v1/plugin-list'


def is_sync_id(value: object) -> TypeGuard[str]:
	"""Check the UUID hex form used for desktop driver session and start IDs."""
	if not isinstance(value, str) or len(value) != 32:
		return False
	try:
		return UUID(hex=value).hex == value
	except ValueError:
		return False


def sync_file_path(profile: Path, name: str) -> Path:
	"""Keep each fixture file at its own location under the resolved profile."""
	path = profile / SYNC_DIRECTORY / name
	if path.resolve() != path:
		raise ValueError('Desktop sync fixture files must stay in their profile')
	return path


class SyncScenario(str, Enum):
	"""Preparation choices passed through the session's private control file."""

	UP_TO_DATE = 'up-to-date'
	SETTINGS_CHANGED = 'settings-changed'
	PLUGINS_CHANGED = 'plugins-changed'


class SyncRequest(str, Enum):
	"""Reads the fixture can hold on a sync worker."""

	SETTINGS = 'settings'
	PLUGINS = 'plugins'

	@classmethod
	def for_path(cls, path: str) -> 'SyncRequest | None':
		if path.startswith(SETTINGS_PREFIX) and len(path.split('/')) == 6:
			return cls.SETTINGS
		if path == PLUGIN_LIST_PATH or path.startswith(PLUGIN_LIST_PATH + '/'):
			return cls.PLUGINS
		return None


class SyncHoldPhase(str, Enum):
	IDLE = 'idle'
	HELD = 'held'
	RELEASED = 'released'
	TIMED_OUT = 'timed-out'
	CANCELLED = 'cancelled'


@dataclass(frozen=True)
class SyncPreparationRequest:
	request_id: str
	scenario: SyncScenario


@dataclass(frozen=True)
class SyncHoldRequest:
	request_id: str
	target: SyncRequest


@dataclass(frozen=True)
class SyncControl:
	"""Only the driver writes these requests, scoped to a confirmed start."""

	start_id: str
	preparation: SyncPreparationRequest | None = None
	hold: SyncHoldRequest | None = None

	@classmethod
	def read(cls, path: Path, start_id: str) -> 'SyncControl':
		data = read_json_object(path, 'control')
		if data is None or data.get('start_id') != start_id:
			return cls(start_id)
		return cls(start_id, _preparation_request(data.get('preparation')),
			_hold_request(data.get('hold')))


def _request_data(data: object) -> tuple[str, dict[str, object]]:
	if not isinstance(data, dict):
		raise ValueError('Malformed sync fixture request record')
	request_id = data.get('request_id')
	if not is_sync_id(request_id):
		raise ValueError('Malformed sync fixture request ID')
	return request_id, data


def _preparation_request(data: object) -> SyncPreparationRequest | None:
	if data is None:
		return None
	request_id, record = _request_data(data)
	return SyncPreparationRequest(request_id, SyncScenario(record.get('scenario')))


def _hold_request(data: object) -> SyncHoldRequest | None:
	if data is None:
		return None
	request_id, record = _request_data(data)
	return SyncHoldRequest(request_id, SyncRequest(record.get('target')))


@dataclass(frozen=True)
class SyncPreparation:
	request_id: str
	error: str | None = None

	@classmethod
	def from_json(cls, data: object) -> 'SyncPreparation | None':
		if data is None:
			return None
		request_id, record = _request_data(data)
		error = record.get('error')
		if error is not None and not isinstance(error, str):
			raise ValueError('Malformed sync fixture preparation result')
		return cls(request_id, error)


@dataclass(frozen=True)
class SyncCommandEvent:
	"""An ordered callback, with the start sequence as its invocation ID."""

	command: str
	phase: str
	sequence: int
	invocation: int


@dataclass(frozen=True)
class SyncDialog:
	"""The visible text of a message box."""

	title: str
	text: str
	informative_text: str
	detailed_text: str


@dataclass(frozen=True)
class SyncStartup:
	"""Freeze the status and dialog evidence at startup completion."""

	message_id: int
	status_history: list[str]
	history_complete: bool
	dialog_count: int


@dataclass
class SyncRuntimeState:
	"""Per-process evidence, separate from the durable fake account documents."""

	session_id: str
	start_id: str
	pid: int
	commands: list[SyncCommandEvent] = field(default_factory=list)
	dialogs: list[SyncDialog] = field(default_factory=list)
	startup: SyncStartup | None = None
	request_counts: dict[str, int] = field(default_factory=dict)
	document_revisions: dict[str, int] = field(default_factory=dict)
	hold: SyncHoldPhase = SyncHoldPhase.IDLE
	hold_id: str | None = None
	preparation: SyncPreparation | None = None

	@classmethod
	def from_json(cls, data: dict[str, object]) -> 'SyncRuntimeState':
		session_id, start_id, pid = (
			data.get('session_id'), data.get('start_id'), data.get('pid'),
		)
		if not (
			is_sync_id(session_id) and is_sync_id(start_id)
			and type(pid) is int and pid > 0
			and 'startup' in data
		):
			raise ValueError('Malformed sync fixture state')
		startup = data['startup']
		hold, hold_id = SyncHoldPhase(data.get('hold')), data.get('hold_id')
		if hold is SyncHoldPhase.IDLE and hold_id is not None or (
			hold is not SyncHoldPhase.IDLE and not is_sync_id(hold_id)
		):
			raise ValueError('Malformed sync fixture hold ID')
		return cls(
			session_id, start_id, pid,
			commands=_records(data.get('commands'), SyncCommandEvent),
			dialogs=_records(data.get('dialogs'), SyncDialog),
			startup=None if startup is None else _record(startup, SyncStartup),
			request_counts=_counts(data.get('request_counts')),
			document_revisions=_counts(data.get('document_revisions')),
			hold=hold, hold_id=hold_id,
			preparation=SyncPreparation.from_json(data.get('preparation')),
		)


_Record = TypeVar('_Record', SyncCommandEvent, SyncDialog, SyncStartup)


def _records(value: object, record: type[_Record]) -> list[_Record]:
	if not isinstance(value, list):
		raise ValueError('Malformed sync fixture state records')
	return [_record(item, record) for item in value]


def _record(value: object, record: type[_Record]) -> _Record:
	if not isinstance(value, dict):
		raise ValueError('Malformed sync fixture state record')
	record_fields = fields(record)
	if not all(_valid_field(value.get(item.name), item.type) for item in record_fields):
		raise ValueError(f'Malformed sync fixture state record {record.__name__}')
	return record(**{item.name: value[item.name] for item in record_fields})


def _valid_field(value: object, kind: type) -> bool:
	if kind == list[str]:
		return isinstance(value, list) and all(isinstance(text, str) for text in value)
	if kind is int:
		return type(value) is int and value >= 0
	return type(value) is kind


def _counts(value: object) -> dict[str, int]:
	if not isinstance(value, dict) or not all(
		isinstance(key, str) and type(count) is int and count >= 0
		for key, count in value.items()
	):
		raise ValueError('Malformed sync fixture state counters')
	return value


def read_json_object(path: Path, label: str) -> dict[str, object] | None:
	"""Read a private fixture file, distinguishing absence from invalid JSON."""
	try:
		data = json.loads(
			path.read_text(encoding='utf-8'), parse_constant=_reject_constant,
		)
	except FileNotFoundError:
		return None
	except (ValueError, RecursionError) as error:
		raise ValueError(f'Malformed sync fixture {label}') from error
	if not isinstance(data, dict):
		raise ValueError(f'Sync fixture {label} must be a JSON object')
	return data


def _reject_constant(_constant: str) -> NoReturn:
	raise ValueError('Sync fixture files require finite JSON numbers')
