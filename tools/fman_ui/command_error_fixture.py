"""Stage and validate the safe command-error fixture for one driver session."""

from dataclasses import asdict, dataclass
import importlib.util
import json
from pathlib import Path
from shutil import copytree
from typing import Any, Callable


PLUGIN_NAME = 'Command Error Test Plugin'


def _load_shared_names():
	# Loaded by path: importing the fman package would pull Qt into every command.
	path = (Path(__file__).resolve().parents[2] / 'src' / 'main' / 'python' /
		'fman' / 'impl' / 'ui_command_error_names.py')
	spec = importlib.util.spec_from_file_location('ui_command_error_names', path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


_names = _load_shared_names()
FIXTURE_MARKER = _names.FIXTURE_MARKER
FIXTURE_COMMAND = _names.COMMAND_NAME
CONFIG_NAME = _names.CONFIG_NAME
METADATA_NAME = _names.METADATA_NAME
RECEIPTS_NAME = _names.RECEIPTS_NAME
RECORDING_DEMO_ID = _names.RECORDING_DEMO_ID
RECORDING_DEMO_NAME = _names.RECORDING_DEMO_NAME


@dataclass(frozen=True)
class CommandErrorFixtureMetadata:
	"""What the session manifest records about one staged fixture."""
	session_id: str
	profile: str
	command: str
	receipt_path: str
	endpoint: str | None = None
	start_id: str | None = None

	def to_dict(self) -> dict[str, str | None]:
		return asdict(self)


@dataclass(frozen=True)
class CommandErrorReceipt:
	"""One synthetic report the loopback receiver accepted."""
	session_id: str
	start_id: str
	created_at: str
	report: dict[str, Any]


def prepare_fixture(profile: Path, repository_root: Path,
		session_id: str) -> CommandErrorFixtureMetadata:
	profile = Path(profile).resolve()
	root = Path(repository_root).resolve()
	template = root / 'tools' / 'fman_ui' / 'command_error_test_plugin' / PLUGIN_NAME
	if not template.is_dir():
		raise FileNotFoundError('Command-error fixture plugin template is missing.')
	plugin = profile / 'Plugins' / 'User' / PLUGIN_NAME
	if plugin.exists():
		raise FileExistsError('Command-error fixture plugin already exists.')
	plugin.parent.mkdir(parents=True, exist_ok=True)
	copytree(template, plugin)
	config = {
		'session_id': session_id,
		'profile': str(profile),
		'command': FIXTURE_COMMAND,
	}
	config_path = profile / 'Local' / CONFIG_NAME
	config_path.parent.mkdir(parents=True, exist_ok=True)
	config_path.write_text(json.dumps(config, indent=2), encoding='utf-8')
	return CommandErrorFixtureMetadata(
		session_id, str(profile), FIXTURE_COMMAND,
		str(profile / 'Local' / RECEIPTS_NAME))


def read_startup_metadata(profile: Path,
		session_id: str) -> CommandErrorFixtureMetadata:
	profile = Path(profile).resolve()
	if profile.name != 'profile' or profile.parent.name != session_id or \
			profile.parent.parent.resolve() != _names.driver_root().resolve():
		raise RuntimeError(
			'Command-error fixture profile is outside this driver session.')
	metadata_path = profile / 'Local' / METADATA_NAME
	try:
		metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
	except (OSError, ValueError) as error:
		raise RuntimeError(
			'Command-error fixture receiver did not initialize.') from error
	if not isinstance(metadata, dict) or metadata.get('profile') != str(profile) or \
			metadata.get('session_id') != session_id or \
			metadata.get('receipt_path') != str(profile / 'Local' / RECEIPTS_NAME) or \
			not isinstance(metadata.get('start_id'), str) or \
			not isinstance(metadata.get('endpoint'), str) or \
			not metadata['endpoint'].startswith('http://127.0.0.1:'):
		raise RuntimeError('Command-error fixture receiver metadata is invalid.')
	return CommandErrorFixtureMetadata(
		session_id, str(profile), FIXTURE_COMMAND, metadata['receipt_path'],
		metadata['endpoint'], metadata['start_id'])


def read_receipts(profile: Path, session_id: str, start_id: str,
		endpoint: str) -> tuple[CommandErrorReceipt, ...]:
	profile = Path(profile).resolve()
	metadata = read_startup_metadata(profile, session_id)
	if metadata.start_id != start_id:
		raise RuntimeError('Command-error fixture metadata is stale for this start.')
	if metadata.endpoint != endpoint:
		raise RuntimeError('Command-error fixture endpoint metadata is stale.')
	receipt_path = profile / 'Local' / RECEIPTS_NAME
	try:
		data = json.loads(receipt_path.read_text(encoding='utf-8'))
	except (OSError, ValueError) as error:
		raise RuntimeError(
			'Command-error fixture receipts are missing or malformed.') from error
	if not isinstance(data, dict) or data.get('session_id') != session_id or \
			data.get('start_id') != start_id or \
			not isinstance(data.get('receipts'), list):
		raise RuntimeError(
			'Command-error fixture receipt snapshot is stale or invalid.')
	if any(not isinstance(item, dict) or item.get('session_id') != session_id or
			item.get('start_id') != start_id or
			not isinstance(item.get('created_at'), str) or
			not isinstance(item.get('report'), dict) for item in data['receipts']):
		raise RuntimeError('Command-error fixture receipt records are malformed.')
	return tuple(CommandErrorReceipt(
		session_id, start_id, item['created_at'], item['report'])
		for item in data['receipts'])


def command_error_reports(session: dict[str, Any]) -> dict[str, Any]:
	"""Return the reports the session's loopback receiver accepted."""
	fixture = session.get('command_error_fixture')
	if not isinstance(fixture, dict):
		raise RuntimeError('Command-error fixture is not enabled for this session.')
	profile = Path(session['profile']).resolve()
	if fixture.get('profile') != str(profile) or \
			fixture.get('session_id') != session.get('session_id') or \
			not isinstance(fixture.get('start_id'), str) or \
			not isinstance(fixture.get('endpoint'), str):
		raise RuntimeError('Command-error fixture session metadata is invalid.')
	reports = read_receipts(
		profile, session['session_id'], fixture['start_id'], fixture['endpoint'])
	return {
		'session_id': session['session_id'],
		'start_id': fixture['start_id'],
		'endpoint': fixture.get('endpoint'),
		'receipt_path': str(profile / 'Local' / RECEIPTS_NAME),
		'receipt_count': len(reports),
		'reports': [receipt.report for receipt in reports],
	}


def stage_fixture(session: dict[str, Any], profile: Path,
		repository_root: Path) -> None:
	"""Stage the fixture plugin and record it in the session manifest."""
	session['command_error_fixture'] = prepare_fixture(
		profile, repository_root, session['session_id']).to_dict()


def refresh_startup_metadata(session: dict[str, Any],
		kill_process: Callable[[int, float], None]) -> None:
	"""Record the receiver a (re)started fman opened; stop fman when it is missing."""
	if not session.get('command_error_fixture'):
		return
	try:
		metadata = read_startup_metadata(session['profile'], session['session_id'])
	except (OSError, RuntimeError, ValueError):
		kill_process(session.get('fman_pid', session['pid']),
			session.get('fman_start_time', session['start_time']))
		raise
	session['command_error_fixture'] = metadata.to_dict()
