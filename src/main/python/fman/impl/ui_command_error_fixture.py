"""Validate and own the explicitly opted-in local command-error fixture."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

from fbs_runtime.application_context import is_frozen

from fman.impl.app_error_report import AppErrorReporter
from fman.impl.scripting.config import ScriptingApiConfig
from fman.impl.ui_command_error_names import (
	COMMAND_NAME, CONFIG_NAME, FIXTURE_MARKER, driver_root,
)
from fman.impl.ui_error_report_server import UiErrorReportServer


SESSION_NAME = 'session.json'


@dataclass(frozen=True)
class UiCommandErrorFixtureConfig:
	session_id: str
	profile: Path


class UiCommandErrorFixture:
	"""Own the loopback receiver for one isolated fman process."""

	def __init__(self, server: UiErrorReportServer,
			reporter: AppErrorReporter) -> None:
		self.server = server
		self.reporter = reporter

	def close(self) -> None:
		self.server.close()


def _read_object(path: Path, label: str) -> dict[str, Any]:
	try:
		value = json.loads(path.read_text(encoding='utf-8'))
	except (OSError, ValueError) as error:
		raise RuntimeError('%s is missing or malformed.' % label) from error
	if not isinstance(value, dict):
		raise RuntimeError('%s must contain a JSON object.' % label)
	return value


def _validated_config(profile: str | Path) -> UiCommandErrorFixtureConfig | None:
	profile = Path(profile).resolve()
	marker = os.environ.get(FIXTURE_MARKER)
	if marker is None:
		return None
	if is_frozen():
		raise RuntimeError('The command-error fixture is development-only.')
	if Path(marker).resolve() != profile:
		raise RuntimeError('Command-error fixture marker does not match profile.')
	if profile.name != 'profile' or profile.parent.parent.resolve() != \
			driver_root().resolve():
		raise RuntimeError('Command-error fixture profile is outside a driver session.')
	config = _read_object(profile / 'Local' / CONFIG_NAME,
		'Command-error fixture configuration')
	manifest = _read_object(profile.parent / SESSION_NAME,
		'Command-error fixture session manifest')
	fixture = manifest.get('command_error_fixture')
	if not isinstance(fixture, dict):
		raise RuntimeError('Command-error fixture is absent from the session manifest.')
	if config.get('profile') != str(profile) or \
			fixture.get('profile') != str(profile) or \
			config.get('session_id') != manifest.get('session_id') or \
			fixture.get('session_id') != manifest.get('session_id') or \
			manifest.get('session_id') != profile.parent.name:
		raise RuntimeError(
			'Command-error fixture configuration does not match session.')
	if config.get('command') != COMMAND_NAME or fixture.get('command') != COMMAND_NAME:
		raise RuntimeError('Command-error fixture command is invalid.')
	return UiCommandErrorFixtureConfig(manifest['session_id'], profile)


def start_development_fixture(profile: str | Path, local_settings: Any,
		fman_version: str, app: Any) -> AppErrorReporter | None:
	"""Return the opt-in reporter, or ``None`` for ordinary development runs."""
	config = _validated_config(profile)
	if config is None:
		return None
	automation = ScriptingApiConfig.from_settings(local_settings)
	if not automation.enabled or not automation.automation:
		raise RuntimeError('Command-error fixture requires scripting automation.')
	if local_settings.get('error_reports', None) is not False or \
			local_settings.get('usage_metrics', None) is not False:
		raise RuntimeError(
			'Command-error fixture requires reports and metrics to be disabled.')
	server = UiErrorReportServer(config.profile, config.session_id).start()
	try:
		reporter = AppErrorReporter(
			server.base_url, fman_version, local_settings)
		fixture = UiCommandErrorFixture(server, reporter)
		app.aboutToQuit.connect(fixture.close)
	except Exception:
		server.close()
		raise
	return reporter
