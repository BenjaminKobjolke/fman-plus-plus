"""Command line driver for an isolated fman UI automation session."""

import functools
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import uuid

from build_info import describe_build
from parser import parser as _parser
from process_launch import detached_popen, describe_refused, log_tail
from restart import restart_session
from test_editor import with_test_editor
from fixtures import (
	copy_video_fixture, make_archive_fixture, make_deep_folder, make_fixture,
	make_large_folder,
	install_drop_plugin, install_platform_test_plugin, make_drop_source,
	install_favorites_plugin,
	make_mapped_drive_fixture, make_virtual_phone_fixture,
	MAPPED_DRIVE_APP_NAME, MAPPED_DRIVE_FILE, VIRTUAL_PHONE_DEVICE_NAME,
	VIRTUAL_PHONE_MTP_ROOT,
	APPS_SETTINGS_PATH,
	parse_core_settings,
	validate_archive_count, validate_deep_count, validate_large_count,
	write_core_settings,
)
from plugin_info_catalog import plugin_info_catalog
from mapped_drive import map_drive, unmap_session_drive
from network_share import make_network_share
from shortcut_fixtures import make_shortcut_fixtures
from dispatch import dispatch
from session_select import CURRENT_FILE, clear_current, select_session
from session_reaper import (
	SESSION_FILE, close_session, fman_process_identity, kill_process,
	process_start_time, reap_stale, start_virtual_phone, stop_virtual_phone,
)
from startup_prompts import read_startup_prompts
from installer_session import run_installer
WINDOW_SIZE = {'width': 1280, 'height': 800}


def _root():
	return Path(os.environ.get('TEMP') or tempfile.gettempdir()) / 'fman-ui'


def _current_path():
	return _root() / CURRENT_FILE


def _read_current(session_id=None):
	return select_session(_root(), session_id, time.time())


def _write_session(session, session_root):
	data = json.dumps(session, indent=2)
	Path(session_root, SESSION_FILE).write_text(data, encoding='utf-8')
	current_path = _current_path()
	current_path.parent.mkdir(parents=True, exist_ok=True)
	current_path.write_text(data, encoding='utf-8')


def _clear_current(session):
	clear_current(_current_path(), session)


def _api(session, method, path, payload=None):
	token = Path(session['token_path']).read_text(encoding='utf-8').strip()
	data = None if payload is None else json.dumps(payload).encode('utf-8')
	request = Request(
		'http://127.0.0.1:%d%s' % (session['port'], path), data=data,
		headers={'Authorization': 'Bearer ' + token}, method=method,
	)
	try:
		with urlopen(request, timeout=3) as response:
			if response.headers.get_content_type() == 'image/png':
				return response.read()
			return json.loads(response.read().decode('utf-8'))
	except HTTPError as error:
		try:
			message = json.loads(error.read().decode('utf-8')).get('error')
		except (ValueError, AttributeError):
			message = str(error)
		raise RuntimeError(message or str(error)) from error


def _reserve_port():
	with socket.socket() as listener:
		listener.bind(('127.0.0.1', 0))
		return listener.getsockname()[1]


def _wait_for_state(session, process, log_path):
	deadline = time.monotonic() + 60
	while time.monotonic() < deadline:
		identity = fman_process_identity(process.pid)
		if identity is not None and identity != (
				session.get('fman_pid'), session.get('fman_start_time')):
			session['fman_pid'], session['fman_start_time'] = identity
			_write_session(session, Path(session['profile']).parent)
		try:
			return _api(session, 'GET', '/v1/state')
		except (OSError, RuntimeError, URLError):
			if process.poll() is not None:
				break
			time.sleep(.25)
	if process.poll() is None:
		kill_process(session.get('fman_pid', process.pid),
			session.get('fman_start_time', session['start_time']))
	raise RuntimeError(
		'fman did not start; log tail: ' + '\n'.join(log_tail(log_path)))


def _start_fman(session, session_root, open_launch_folders=True):
	profile = session['profile']
	environment = os.environ.copy()
	environment['FMAN_DATA_DIRECTORY'] = profile
	environment.pop('FMAN_UI_PLUGIN_INFO_FIXTURES', None)
	environment.pop('FMAN_UI_PLUGIN_INFO_CATALOG', None)
	if session.get('plugin_info_fixtures'):
		environment['FMAN_UI_PLUGIN_INFO_FIXTURES'] = '1'
		environment['FMAN_UI_PLUGIN_INFO_CATALOG'] = json.dumps(
			plugin_info_catalog())
	environment['PYTHONPATH'] = str(
		Path(__file__).resolve().parents[2] / 'src' / 'main' / 'python'
	)
	main = Path(environment['PYTHONPATH']) / 'fman' / 'main.py'
	log_path = Path(session_root) / 'fman.log'
	with log_path.open('ab') as log:
		command = [os.environ.get('FMAN_PYTHON', sys.executable), str(main)]
		if open_launch_folders:
			command.extend([session['left'], session['right']])
		if 'demo' in session:
			command.extend(['--automation-demo', str(session['demo'])])
		process = detached_popen(
			command,
			cwd=str(Path(__file__).resolve().parents[2]), env=environment,
			stdout=log, stderr=subprocess.STDOUT,
		)
	session.pop('fman_pid', None)
	session.pop('fman_start_time', None)
	session['pid'] = process.pid
	session['start_time'] = process_start_time(process.pid)
	identity = fman_process_identity(process.pid)
	if identity is not None:
		session['fman_pid'], session['fman_start_time'] = identity
	_write_session(session, session_root)
	state = _wait_for_state(session, process, log_path)
	prompts = read_startup_prompts(session, _api)
	state['startup_prompts'] = prompts
	session['startup_prompts'] = prompts
	window = _api(session, 'POST', '/v1/window', WINDOW_SIZE)
	state['window'] = window
	session['window'] = window
	_write_session(session, session_root)
	return state


def _validate_launch_args(args):
	validate_large_count(args.large)
	validate_deep_count(args.deep)
	validate_archive_count(args.archive)
	archive_large_file = getattr(args, 'archive_large_file', False)
	core_settings = parse_core_settings(args.core_settings)
	previous_version = getattr(args, 'previous_version', None)
	first_start = getattr(args, 'first_start', False)
	demo = getattr(args, 'demo', None)
	drop_plugin = getattr(args, 'drop_plugin', False)
	platform_test_plugin = getattr(args, 'platform_test_plugin', False)
	plugin_info_fixtures = getattr(args, 'plugin_info_fixtures', False)
	mapped_drive = getattr(args, 'mapped_drive', False)
	virtual_phone = getattr(args, 'virtual_phone', False)
	if virtual_phone and os.name != 'nt':
		raise ValueError('--virtual-phone is supported on Windows only.')
	if mapped_drive and os.name != 'nt':
		raise ValueError('--mapped-drive is supported on Windows only.')
	if mapped_drive and (args.left or args.right):
		raise ValueError('--mapped-drive cannot be combined with --left or --right.')
	shortcuts = getattr(args, 'shortcuts', False)
	if shortcuts and os.name != 'nt':
		raise ValueError('--shortcuts is supported on Windows only.')
	if shortcuts and (args.left or mapped_drive):
		raise ValueError(
			'--shortcuts cannot be combined with --left or --mapped-drive.')
	if first_start and previous_version is not None:
		raise ValueError('--first-start cannot be used with --previous-version.')
	if previous_version is not None and not previous_version.strip():
		raise ValueError('previous version must not be empty.')
	return (archive_large_file, core_settings, previous_version, first_start,
		demo, drop_plugin, platform_test_plugin, plugin_info_fixtures,
		mapped_drive, virtual_phone)


def _make_launch_fixtures(args, session_root, now, mapped_drive, virtual_phone,
		archive_large_file):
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
		copy_video_fixture(left, Path(__file__).resolve().parents[2])
	if not args.right:
		make_fixture(right, now)
	if not args.left:
		make_large_folder(left, args.large, now)
		deep = make_deep_folder(left, args.deep)
		archive = make_archive_fixture(
			left, args.archive, include_large_file=archive_large_file)
	else:
		deep = None
		archive = None
	return left, right, mapped_fixture, virtual_phone_storage, deep, archive


def _write_launch_settings(profile, port, core_settings, first_start, demo,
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


def _add_optional_session_data(session, virtual_phone_storage, session_id,
		deep, archive, demo, plugin_info_fixtures):
	if deep is not None:
		session['deep'] = str(deep)
	if archive is not None:
		session['archive'] = str(archive)
	if demo is not None:
		session['demo'] = demo
	if plugin_info_fixtures:
		session['plugin_info_fixtures'] = True
	if virtual_phone_storage is not None:
		session['virtual_phone'] = {
			'session_id': session_id,
			'storage': str(virtual_phone_storage),
			'device_name': VIRTUAL_PHONE_DEVICE_NAME,
			'mtp_root': VIRTUAL_PHONE_MTP_ROOT,
		}


def _cleanup_failed_launch(session, session_root):
	_clear_current(session)
	try:
		unmap_session_drive(session)
	except OSError:
		pass
	if 'virtual_phone' in session:
		stop_error_message = None
		try:
			stop_virtual_phone(session['virtual_phone'])
		except RuntimeError as stop_error:
			stop_error_message = str(stop_error)
			session['virtual_phone_cleanup_error'] = stop_error_message
		(session_root / SESSION_FILE).write_text(
			json.dumps(session, indent=2), encoding='utf-8')
		if 'virtual_phone_cleanup_error' in session:
			return stop_error_message
	shutil.rmtree(session_root, ignore_errors=True)
	return None


def _launch(args):
	(archive_large_file, core_settings, previous_version, first_start, demo,
		drop_plugin, platform_test_plugin, plugin_info_fixtures, mapped_drive,
		virtual_phone) = _validate_launch_args(args)
	favorites_plugin = getattr(args, 'favorites_plugin', False)
	now = time.time()
	root = _root()
	root.mkdir(parents=True, exist_ok=True)
	reap_stale(root, now)
	session_id = uuid.uuid4().hex
	session_root = root / session_id
	profile = session_root / 'profile'
	test_editor = getattr(args, 'test_editor', False)
	if test_editor:
		core_settings = with_test_editor(core_settings, session_root)
	(left, right, mapped_fixture, virtual_phone_storage, deep,
		archive) = _make_launch_fixtures(
			args, session_root, now, mapped_drive, virtual_phone,
			archive_large_file)
	port = _reserve_port()
	token_path = _write_launch_settings(
		profile, port, core_settings, first_start, demo, previous_version)
	drop_source = make_drop_source(session_root)
	session = {
		'session_id': session_id, 'pid': None, 'port': port,
		'token_path': str(token_path), 'profile': str(profile),
		'left': str(left), 'right': str(right),
		'drop_source': str(drop_source),
		'build': describe_build(
			Path(__file__).resolve().parents[2],
			os.environ.get('FMAN_PYTHON', sys.executable),
		).to_dict(),
	}
	_add_optional_session_data(
		session, virtual_phone_storage, session_id, deep, archive, demo,
		plugin_info_fixtures)
	if test_editor:
		session['test_editor'] = True
	try:
		if virtual_phone_storage is not None:
			(session_root / SESSION_FILE).write_text(
				json.dumps(session, indent=2), encoding='utf-8')
		if virtual_phone_storage is not None:
			start_virtual_phone(session_id, virtual_phone_storage)
		if mapped_fixture is not None:
			mapping = map_drive(mapped_fixture.parent)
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
				os.environ.get('FMAN_PYTHON', sys.executable),
				str(Path(__file__).with_name('open_with_test_app.py')),
				'--expected-file', drive_file,
				'--session-root', str(session_root), '{file}',
			])
			apps_path = profile.joinpath(*APPS_SETTINGS_PATH)
			apps_path.parent.mkdir(parents=True, exist_ok=True)
			apps_path.write_text(json.dumps({
				MAPPED_DRIVE_APP_NAME: app_command,
			}, indent=2), encoding='utf-8')
		if drop_plugin:
			install_drop_plugin(profile, Path(__file__).resolve().parents[2])
			session['drop_plugin'] = True
		if platform_test_plugin:
			install_platform_test_plugin(
				profile, Path(__file__).resolve().parents[2])
			session['platform_test_plugin'] = True
		if favorites_plugin:
			favorites_plugin_dir = install_favorites_plugin(
				profile, Path(__file__).resolve().parents[2])
			session['favorites_plugin_dir'] = str(favorites_plugin_dir)
		if getattr(args, 'network_share', False):
			fixture = make_network_share(session_root, now)
			session['network_share'] = fixture.url
			session['network_share_unc'] = fixture.unc
		if getattr(args, 'shortcuts', False):
			session['shortcuts'] = make_shortcut_fixtures(left).to_dict()
		_write_session(session, session_root)
		_start_fman(session, session_root)
		_write_session(session, session_root)
	except Exception as error:
		cleanup_error_message = _cleanup_failed_launch(session, session_root)
		if cleanup_error_message is not None:
			raise RuntimeError('%s; %s' % (error, cleanup_error_message)) from error
		raise
	detached_popen(
		[
			sys.executable,
			str(Path(__file__).with_name('session_reaper.py')),
			str(session_root),
	], stdin=subprocess.DEVNULL,
		stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
		cwd=str(Path(__file__).resolve().parents[2]),
	)
	_current_path().write_text(json.dumps(session, indent=2), encoding='utf-8')
	return session


def _settle(milliseconds):
	if milliseconds:
		time.sleep(milliseconds / 1000)


def _run(args):
	if args.action == 'installer':
		return run_installer(args)
	if args.action == 'launch':
		return _launch(args)
	session = _read_current(getattr(args, 'session', None))
	if args.action == 'close':
		session_root = Path(session['profile']).parent
		if 'start_time' not in session and session.get('pid') is not None:
			subprocess.run(['taskkill', '/PID', str(session['pid']), '/T', '/F'],
				check=False, stdout=subprocess.DEVNULL,
				stderr=subprocess.DEVNULL)
		removed_entries = close_session(session_root)
		_clear_current(session)
		return {'ok': True, 'recycle_bin_entries_removed': removed_entries}
	if args.action == 'restart':
		start_fman = functools.partial(_start_fman, open_launch_folders=False) \
			if getattr(args, 'restore_panes', False) else _start_fman
		return restart_session(session, _api, start_fman, _current_path())
	try:
		return dispatch(args, session, _api, _settle)
	except URLError as error:
		if isinstance(error.reason, ConnectionRefusedError):
			raise RuntimeError(describe_refused(session)) from error
		raise


def main(argv=None):
	try:
		args = _parser().parse_args(argv)
		result = _run(args)
		print(json.dumps(result))
		return 0
	except (OSError, ValueError, RuntimeError, URLError) as error:
		print(json.dumps({'error': str(error)}))
		return 1


if __name__ == '__main__':
	sys.exit(main())
