"""Validated options for the owned command-error screenshot recording."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable, TypeVar

from command_error_fixture import (
	command_error_reports, RECORDING_DEMO_ID, RECORDING_DEMO_NAME,
)
from window_size import MIN_HEIGHT, MIN_WIDTH


MAX_RECORDING_WIDTH = 7680
MAX_RECORDING_HEIGHT = 4320
Session = TypeVar('Session')
Result = TypeVar('Result')
RECORDING_TIMEOUT_S = 60
POLL_INTERVAL_S = .1
SYNTHETIC_TOKEN = 'fake_fixture_token_20503'
SYNTHETIC_EMAIL = 'fixture-report@example.invalid'


@dataclass(frozen=True)
class RecordingOptions:
	"""Recorder endpoint, capture size, and external evidence destination."""

	port: int
	width: int
	height: int
	evidence: Path

	def __post_init__(self) -> None:
		if not 1 <= self.port <= 65535:
			raise ValueError('Recorder port must be between 1 and 65535.')
		if not MIN_WIDTH <= self.width <= MAX_RECORDING_WIDTH:
			raise ValueError('Recorder width is outside the supported range.')
		if not MIN_HEIGHT <= self.height <= MAX_RECORDING_HEIGHT:
			raise ValueError('Recorder height is outside the supported range.')
		if not self.evidence.is_absolute() or self.evidence.suffix.lower() != '.json':
			raise ValueError('Evidence destination must be an absolute JSON path.')

	@classmethod
	def from_namespace(cls, args: Any) -> 'RecordingOptions':
		return cls(args.port, args.width, args.height, Path(args.evidence))

	def session_data(self) -> dict[str, Any]:
		return {
			'demo_id': RECORDING_DEMO_ID,
			'demo_name': RECORDING_DEMO_NAME,
			'port': self.port,
			'width': self.width,
			'height': self.height,
			'evidence': str(self.evidence),
		}


def run_owned_recording(
	options: RecordingOptions,
	start_session: Callable[[RecordingOptions], Session],
	record: Callable[[Session, RecordingOptions], Result],
	close_session: Callable[[Session], None],
) -> Result:
	"""Keep the foreground session alive only for its recording callback."""
	session = None
	try:
		session = start_session(options)
		return record(session, options)
	finally:
		if session is not None:
			close_session(session)


def record_command_error_demo(
	session: dict[str, Any],
	options: RecordingOptions,
	api: Callable[[dict[str, Any], str, str], dict[str, Any]],
	*,
	timeout_s: float = RECORDING_TIMEOUT_S,
	poll_interval_s: float = POLL_INTERVAL_S,
	clock: Callable[[], float] = time.monotonic,
	sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
	"""Observe the real demo transitions and persist its validated local receipt."""
	settings = _disabled_report_settings(session)
	start_id = _checked_start_id(session, options)
	baseline_message_id = _baseline_message_id(session, api)
	deadline = clock() + timeout_s
	observations: list[dict[str, Any]] = []
	phase = 'dialog'
	while clock() < deadline:
		readout = command_error_reports(session)
		count = _receipt_count(readout, session, start_id)
		dialog, status = _poll_app(session, api, phase)
		fixture_dialog = _is_fixture_dialog(dialog)
		if phase in _WAITING_PHASES:
			dialog_shown, next_phase, early_receipt = _WAITING_PHASES[phase]
			if count != 0:
				raise RuntimeError(early_receipt)
			if fixture_dialog == dialog_shown:
				observations.append(_observation(phase, count, dialog))
				phase = next_phase
		elif _receipt_sent(count, fixture_dialog, status, baseline_message_id):
			_validate_manual_receipt(readout)
			observations.append(_observation('sent', count, dialog, status))
			result = {
				'session_id': session['session_id'], 'start_id': start_id,
				'demo_id': RECORDING_DEMO_ID,
				'demo_name': RECORDING_DEMO_NAME,
				'recording': options.session_data(),
				'settings': {
					'error_reports': settings['error_reports'],
					'usage_metrics': settings['usage_metrics'],
				},
				'observations': observations, 'readout': readout,
			}
			_write_evidence(options.evidence, result)
			return result
		sleep(poll_interval_s)
	raise TimeoutError(
		'Recording timed out while waiting for the %s state.' % phase)


# Phases before the report is sent: (fixture dialog shown?, next phase, error
# when a receipt already arrived). The observation is named after the phase.
_WAITING_PHASES = {
	'dialog': (True, 'dismissed',
		'A report arrived before the dialog was shown.'),
	'dismissed': (False, 'send_dialog',
		'A receipt arrived after dismissing the dialog.'),
	'send_dialog': (True, 'sent',
		'A report arrived before Send report was activated.'),
}


def _disabled_report_settings(session: dict[str, Any]) -> dict[str, Any]:
	settings_path = Path(session['profile']) / 'Local' / 'Settings.json'
	try:
		settings = json.loads(settings_path.read_text(encoding='utf-8'))
	except (OSError, ValueError) as error:
		raise RuntimeError('Recording settings are missing or malformed.') from error
	if not isinstance(settings, dict) or settings.get('error_reports') is not False or \
			settings.get('usage_metrics') is not False:
		raise RuntimeError('Automatic reports and usage metrics must stay disabled.')
	return settings


def _checked_start_id(session: dict[str, Any], options: RecordingOptions) -> str:
	"""Validate the fixture and evidence path; return the app start identity."""
	fixture = session.get('command_error_fixture')
	if not isinstance(fixture, dict):
		raise RuntimeError('Command-error fixture is missing from the session.')
	session_root = Path(session['profile']).resolve().parent
	try:
		options.evidence.resolve().relative_to(session_root)
	except ValueError:
		pass
	else:
		raise RuntimeError(
			'Evidence destination must be outside the temporary session.')
	start_id = fixture.get('start_id')
	if not isinstance(start_id, str):
		raise RuntimeError('Command-error fixture start identity is invalid.')
	return start_id


def _baseline_message_id(session: dict[str, Any], api: Callable) -> int:
	message_id = api(session, 'GET', '/v1/status').get('message_id', 0)
	if not isinstance(message_id, int):
		raise RuntimeError('Status readout has an invalid message identity.')
	return message_id


def _receipt_count(readout: dict[str, Any], session: dict[str, Any],
		start_id: str) -> int:
	if readout.get('session_id') != session.get('session_id') or \
			readout.get('start_id') != start_id:
		raise RuntimeError('Receipt readout belongs to a different app start.')
	count = readout.get('receipt_count')
	if not isinstance(count, int) or isinstance(count, bool):
		raise RuntimeError('Receipt readout has an invalid count.')
	return count


def _poll_app(session: dict[str, Any], api: Callable,
		phase: str) -> tuple[Any, dict[str, Any]]:
	try:
		dialog = api(session, 'GET', '/v1/dialog').get('dialog')
		return dialog, api(session, 'GET', '/v1/status')
	except OSError as error:
		raise RuntimeError(
			'The app disconnected while waiting for %s.' % phase) from error


def _receipt_sent(count: int, fixture_dialog: bool, status: dict[str, Any],
		baseline_id: int) -> bool:
	"""True once the one receipt arrived and the app reported it as sent."""
	if count > 1:
		raise RuntimeError('Expected exactly one local report receipt.')
	if count != 1:
		return False
	if fixture_dialog:
		raise RuntimeError('Report receipt arrived while the dialog stayed open.')
	return _is_new_active_status(status, baseline_id)


def _is_fixture_dialog(dialog: Any) -> bool:
	if not isinstance(dialog, dict):
		return False
	return 'UI_COMMAND_ERROR_FIXTURE' in ' '.join(str(dialog.get(key, ''))
		for key in ('title', 'text'))


def _observation(state: str, count: int, dialog: Any,
		status: dict[str, Any] | None = None) -> dict[str, Any]:
	observation: dict[str, Any] = {
		'state': state, 'receipt_count': count,
		'dialog': _safe_dialog_readout(dialog),
	}
	if status is not None:
		observation['status'] = status
	return observation


def _safe_dialog_readout(dialog: Any) -> dict[str, Any] | None:
	if not isinstance(dialog, dict):
		return None
	return {
		'type': dialog.get('type'),
		'fixture_marker_present': _is_fixture_dialog(dialog),
		'buttons': dialog.get('buttons', []),
	}


def _is_new_active_status(status: dict[str, Any], baseline_id: int) -> bool:
	return (
		isinstance(status, dict)
		and isinstance(status.get('message_id'), int)
		and status['message_id'] > baseline_id
		and status.get('active') is True
		and status.get('visible') is True
		and isinstance(status.get('message_text'), str)
		and bool(status['message_text'])
		and status.get('current_text') == status.get('message_text')
	)


def _validate_manual_receipt(readout: dict[str, Any]) -> None:
	reports = readout.get('reports')
	if readout.get('receipt_count') != 1 or not isinstance(reports, list) or \
			len(reports) != 1:
		raise RuntimeError('Expected exactly one local report receipt.')
	report = reports[0]
	if not isinstance(report, dict) or report.get('kind') != 'manual':
		raise RuntimeError('The local receipt is not a manual report.')
	for field in ('message', 'stack'):
		value = report.get(field)
		if not isinstance(value, str) or not value or \
				SYNTHETIC_TOKEN in value or SYNTHETIC_EMAIL in value:
			raise RuntimeError(
				'The local receipt has missing or unredacted %s.' % field)
		if 'UI_COMMAND_ERROR_FIXTURE' not in value or \
				'token=<redacted>' not in value or \
				'email=<redacted>' not in value:
			raise RuntimeError('The local receipt does not prove %s redaction.' % field)


def _write_evidence(path: Path, evidence: dict[str, Any]) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	temporary = None
	try:
		with tempfile.NamedTemporaryFile(
			'w', encoding='utf-8', dir=path.parent,
			prefix=path.name + '.', suffix='.tmp', delete=False,
		) as stream:
			temporary = Path(stream.name)
			json.dump(evidence, stream, indent=2)
			stream.write('\n')
			stream.flush()
			os.fsync(stream.fileno())
		os.replace(temporary, path)
	finally:
		if temporary is not None:
			temporary.unlink(missing_ok=True)
