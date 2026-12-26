"""Command-line options for the driver's isolated signed-in sync fixture."""

from argparse import ArgumentParser, Namespace
from collections.abc import Callable

from fman_impl_loader import load_driver_sync_names


SYNC_FIXTURE_FLAG = '--sync-fixture'
SYNC_FIXTURE_STATE = 'sync-fixture-state'
SYNC_FIXTURE_PREPARE = 'sync-fixture-prepare'
SYNC_FIXTURE_HOLD = 'sync-fixture-hold'
SYNC_FIXTURE_RELEASE = 'sync-fixture-release'
_PLUGIN_UPDATES = 'check_plugin_updates_on_startup'
_names = load_driver_sync_names()


def add_sync_fixture_launch_arg(launch: ArgumentParser) -> None:
	launch.add_argument(SYNC_FIXTURE_FLAG, action='store_true',
		help='start with an isolated synthetic account for sync checks')


def add_sync_fixture_commands(add_parser: Callable[..., ArgumentParser]) -> None:
	for action, help_text in (
		(SYNC_FIXTURE_STATE, 'read the private sync fixture state'),
		(SYNC_FIXTURE_PREPARE, 'prepare a signed-in sync scenario'),
		(SYNC_FIXTURE_HOLD, 'hold the next matching sync read'),
		(SYNC_FIXTURE_RELEASE, 'release the fixture hold'),
	):
		command = add_parser(action, help=help_text)
		command.add_argument('--session', required=True, help='session_id from launch')
		if action == SYNC_FIXTURE_PREPARE:
			command.add_argument('--scenario', required=True,
				choices=[scenario.value for scenario in _names.SyncScenario])
		if action == SYNC_FIXTURE_HOLD:
			command.add_argument('--target', required=True,
				choices=[request.value for request in _names.SyncRequest])


def validate_sync_fixture_launch(
	args: Namespace, core_settings: dict[str, object] | None,
) -> None:
	if not getattr(args, 'sync_fixture', False):
		return
	for flag, enabled in (
		('--demo', getattr(args, 'demo', None) is not None),
		('--first-start', getattr(args, 'first_start', False)),
		('--plugin-info-fixtures', getattr(args, 'plugin_info_fixtures', False)),
		('--plugin-update-fixtures', getattr(args, 'plugin_update_fixtures', False)),
		(_PLUGIN_UPDATES, (core_settings or {}).get(_PLUGIN_UPDATES) is True),
	):
		if enabled:
			raise ValueError(f'{SYNC_FIXTURE_FLAG} cannot be combined with {flag}.')
