"""Arguments, settings, environment and cleanup for launching an fman session."""

import json
import os
from pathlib import Path

from atomic_files import write_json_atomic
from cleanup_stages import CleanupStageError, CleanupStages
import subprocess
import sys
import uuid

from deep_fixture_files import validate_deep_file_count
from document_fixture_args import validate_document_fixture_args
from fixtures import (
	MAPPED_DRIVE_APP_NAME, MAPPED_DRIVE_FILE, VIRTUAL_PHONE_DEVICE_NAME,
	VIRTUAL_PHONE_MTP_ROOT, APPS_SETTINGS_PATH, copy_video_fixture,
	make_fixture, make_mapped_drive_fixture, make_virtual_phone_fixture,
	parse_core_settings,
	validate_archive_count, validate_deep_count, validate_large_count,
	write_core_settings,
)
from frozen_launch import UNSUPPORTED_PLATFORM_MESSAGE, frozen_platform
from mapped_drive import unmap_session_drive
from plugin_info_catalog import plugin_info_catalog
from plugin_update_fixtures import fixture_expectations
from command_error_fixture import FIXTURE_MARKER
from session_cleanup_diagnostics import save_cleanup_failure
from session_cleanup_lock import SessionCleanupBusy, lock_cleanup_path
from session_folder import (
	is_linked_session_folder, session_folder_missing,
	validate_session_metadata,
)
from session_reaper import (
	SESSION_FILE, kill_process, stop_virtual_phone,
)
from session_select import CURRENT_FILE, clear_current
from sync_fixture import configure_sync_environment
from sync_fixture_args import validate_sync_fixture_launch


def driver_python():
	return os.environ.get('FMAN_PYTHON', sys.executable)


def fman_environment(session):
	environment = os.environ.copy()
	environment['FMAN_DATA_DIRECTORY'] = session['profile']
	configure_sync_environment(environment, session)
	environment.pop('FMAN_UI_PLUGIN_INFO_FIXTURES', None)
	environment.pop('FMAN_UI_PLUGIN_INFO_CATALOG', None)
	environment.pop('FMAN_UI_PLUGIN_UPDATE_FIXTURES', None)
	environment.pop('FMAN_UI_PLUGIN_UPDATE_MANIFEST', None)
	environment.pop('FMAN_UI_BINDING_CONFLICT_PROFILE', None)
	environment.pop(FIXTURE_MARKER, None)
	if session.get('plugin_info_fixtures'):
		environment['FMAN_UI_PLUGIN_INFO_FIXTURES'] = '1'
		environment['FMAN_UI_PLUGIN_INFO_CATALOG'] = json.dumps(
			plugin_info_catalog())
	if session.get('plugin_update_fixtures'):
		environment['FMAN_UI_PLUGIN_UPDATE_FIXTURES'] = '1'
		environment['FMAN_UI_PLUGIN_UPDATE_MANIFEST'] = session[
			'plugin_update_fixture_manifest']
	if session.get('binding_conflict_fixture'):
		environment['FMAN_UI_BINDING_CONFLICT_PROFILE'] = str(
			Path(session['profile']).resolve())
	if session.get('command_error_fixture'):
		environment[FIXTURE_MARKER] = str(Path(session['profile']).resolve())
		no_proxy = {'127.0.0.1', 'localhost'}
		for key in ('NO_PROXY', 'no_proxy'):
			no_proxy.update(part.strip() for part in
				environment.get(key, '').split(',') if part.strip())
			environment[key] = ','.join(sorted(no_proxy))
	if session.get('launch_kind') == 'frozen':
		environment.pop('PYTHONPATH', None)
	else:
		environment['PYTHONPATH'] = str(
			Path(__file__).resolve().parents[2] / 'src' / 'main' / 'python'
		)
	return environment


def _validate_large_args(args):
	validate_large_count(args.large)
	if getattr(args, 'large_text', False) and args.large == 0:
		raise ValueError('--large-text requires a positive --large count.')
	if getattr(args, 'large_text', False) and args.left:
		raise ValueError('--large-text cannot be combined with --left.')


def _validate_shortcuts_args(args, mapped_drive):
	if not getattr(args, 'shortcuts', False):
		return
	if os.name != 'nt':
		raise ValueError('--shortcuts is supported on Windows only.')
	if args.left or mapped_drive:
		raise ValueError(
			'--shortcuts cannot be combined with --left or --mapped-drive.')


def _frozen_core_settings(args, core_settings):
	"""Turn auto-update off for a frozen build; checkout launches keep theirs."""
	if getattr(args, 'frozen_exe', None) is None:
		return core_settings
	if frozen_platform() is None:
		raise ValueError(UNSUPPORTED_PLATFORM_MESSAGE)
	return {**(core_settings or {}), 'auto_update': False}


def validate_launch_args(args):
	validate_document_fixture_args(args)
	_validate_large_args(args)
	validate_deep_count(args.deep)
	deep_files = getattr(args, 'deep_files', 0)
	validate_deep_file_count(deep_files, args.deep)
	mapped_drive = getattr(args, 'mapped_drive', False)
	if deep_files and (args.left or mapped_drive):
		raise ValueError(
			'--deep-files cannot be combined with --left or --mapped-drive.')
	validate_archive_count(args.archive)
	archive_large_file = getattr(args, 'archive_large_file', False)
	core_settings = parse_core_settings(args.core_settings)
	validate_sync_fixture_launch(args, core_settings)
	core_settings = _frozen_core_settings(args, core_settings)
	previous_version = getattr(args, 'previous_version', None)
	first_start = getattr(args, 'first_start', False)
	demo = getattr(args, 'demo', None)
	plugin_info_fixtures = getattr(args, 'plugin_info_fixtures', False)
	plugin_update_fixtures = getattr(args, 'plugin_update_fixtures', False)
	command_error_fixture = getattr(args, 'command_error_fixture', False)
	virtual_phone = getattr(args, 'virtual_phone', False)
	if virtual_phone and os.name != 'nt':
		raise ValueError('--virtual-phone is supported on Windows only.')
	if mapped_drive and os.name != 'nt':
		raise ValueError('--mapped-drive is supported on Windows only.')
	if mapped_drive and (args.left or args.right):
		raise ValueError('--mapped-drive cannot be combined with --left or --right.')
	if getattr(args, 'network_share', False) and os.name != 'nt':
		raise ValueError('--network-share is supported on Windows only.')
	_validate_shortcuts_args(args, mapped_drive)
	if first_start and previous_version is not None:
		raise ValueError('--first-start cannot be used with --previous-version.')
	if command_error_fixture and first_start:
		raise ValueError(
			'--command-error-fixture cannot be combined with --first-start.')
	if command_error_fixture and demo is not None:
		raise ValueError('--command-error-fixture cannot be combined with --demo.')
	if previous_version is not None and not previous_version.strip():
		raise ValueError('previous version must not be empty.')
	return (archive_large_file, core_settings, previous_version, first_start,
		demo, plugin_info_fixtures, plugin_update_fixtures, mapped_drive,
		virtual_phone)


def make_pane_fixtures(args, session_root, now, mapped_drive, virtual_phone,
		repository_root):
	left = Path(args.left).resolve() if args.left else session_root / 'left'
	right = Path(args.right).resolve() if args.right else session_root / 'right'
	mapped_fixture = None
	virtual_phone_storage = None
	if virtual_phone:
		virtual_phone_storage = make_virtual_phone_fixture(session_root)
	if mapped_drive:
		mapped_fixture = make_mapped_drive_fixture(session_root)
		left = mapped_fixture.parent
	elif not args.left:
		make_fixture(left, now)
		copy_video_fixture(left, repository_root)
	if not args.right:
		make_fixture(right, now)
	return left, right, mapped_fixture, virtual_phone_storage


def write_launch_settings(profile, port, core_settings, first_start, demo,
		previous_version):
	local = profile / 'Local'
	local.mkdir(parents=True, exist_ok=True)
	settings = {'single_instance': False, 'scripting_api': {
		'enabled': True, 'automation': True, 'port': port,
		'command_access': 'all', 'allowed_hosts': [],
	}}
	if not first_start and demo is None:
		settings.update({'error_reports': False, 'usage_metrics': False})
	settings_path = local / 'Settings.json'
	settings_path.write_text(json.dumps(settings, indent=2), encoding='utf-8')
	if not first_start:
		# A non-empty session file suppresses first-run onboarding and starts with
		# two deterministic panes, one for each supplied or generated fixture.
		session_settings = {'panes': [{}, {}]}
		if previous_version is not None:
			session_settings['fman_version'] = previous_version
		(local / 'Session.json').write_text(
			json.dumps(session_settings, indent=2), encoding='utf-8')
	token_path = local / 'ScriptingApiToken.txt'
	token_path.write_text(uuid.uuid4().hex, encoding='utf-8')
	write_core_settings(profile, core_settings)
	return token_path


def add_optional_session_data(session, virtual_phone_storage, session_id,
		deep, archive, demo, plugin_info_fixtures, plugin_update_fixtures):
	if deep is not None:
		session['deep'] = str(deep)
	if archive is not None:
		session['archive'] = str(archive)
	if demo is not None:
		session['demo'] = demo
	if plugin_info_fixtures:
		session['plugin_info_fixtures'] = True
	if plugin_update_fixtures:
		session['plugin_update_fixtures'] = fixture_expectations()
	if virtual_phone_storage is not None:
		session['virtual_phone'] = {
			'session_id': session_id,
			'storage': str(virtual_phone_storage),
			'device_name': VIRTUAL_PHONE_DEVICE_NAME,
			'mtp_root': VIRTUAL_PHONE_MTP_ROOT,
		}


def configure_mapped_drive(session, mapping, session_root):
	drive_root = mapping.letter + '\\'
	drive_file = drive_root + MAPPED_DRIVE_FILE
	session.update({
		'left': drive_root,
		'mapped_drive': {
			'letter': mapping.letter, 'path': str(mapping.path),
		},
		'mapped_drive_root': drive_root,
		'mapped_drive_file': drive_file,
	})
	app_command = subprocess.list2cmdline([
		driver_python(),
		str(Path(__file__).with_name('open_with_test_app.py')),
		'--expected-file', drive_file,
		'--session-root', str(session_root), '{file}',
	])
	apps_path = Path(session['profile']).joinpath(*APPS_SETTINGS_PATH)
	apps_path.parent.mkdir(parents=True, exist_ok=True)
	apps_path.write_text(json.dumps({
		MAPPED_DRIVE_APP_NAME: app_command,
	}, indent=2), encoding='utf-8')


def cleanup_failed_launch(session: dict, session_root: Path) -> str | None:
	try:
		with lock_cleanup_path(Path(session_root)) as session_root:
			if is_linked_session_folder(session_root):
				return 'Cannot clean up a linked fman UI session directory.'
			if not session_folder_missing(session_root):
				validate_session_metadata(session_root, session)
				if (error := _cleanup_failed_launch(session, session_root)) is not None:
					return error
			clear_current(session_root.parent / CURRENT_FILE, session_root.name)
	except SessionCleanupBusy as error:
		return str(error)
	return None


def _cleanup_failed_launch(session: dict, session_root: Path) -> str | None:
	pid = session.get('fman_pid', session.get('pid'))
	start_time = session.get('fman_start_time', session.get('start_time'))
	if pid is not None and start_time is not None:
		try:
			kill_process(pid, start_time)
		except Exception as error:
			return 'Could not stop the failed fman session: %s' % error
	try:
		unmap_session_drive(session)
	except CleanupStageError as error:
		save_cleanup_failure(session_root / SESSION_FILE, session, error)
		return str(error)
	except OSError:
		pass
	if 'virtual_phone' in session:
		stop_error_message = None
		try:
			stop_virtual_phone(session['virtual_phone'])
		except RuntimeError as stop_error:
			stop_error_message = str(stop_error)
			session['virtual_phone_cleanup_error'] = stop_error_message
		write_json_atomic(session_root / SESSION_FILE, session)
		if 'virtual_phone_cleanup_error' in session:
			return stop_error_message
	try:
		CleanupStages().remove_session_directory(session_root)
	except CleanupStageError as error:
		save_cleanup_failure(session_root / SESSION_FILE, session, error)
		return str(error)
	return None
