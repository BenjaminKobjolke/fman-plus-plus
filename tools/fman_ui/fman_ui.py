"""Command line driver for an isolated fman UI automation session."""

import functools
import json
import os
import psutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
import uuid

from build_info import describe_build
from atomic_files import write_json_atomic
from frozen_launch import launch_command, launch_kind_fields
from parser import parser as _parser
from process_launch import detached_popen, describe_refused, log_tail
from restart import restart_session
from test_editor import with_test_editor
from fixtures import (
	copy_video_fixture, make_archive_fixture, make_deep_folder,
	make_drop_source, make_fixture, make_large_folder,
	make_mapped_drive_fixture, make_virtual_phone_fixture,
)
from launch_extras import install_launch_extras
from launch_setup import (
	add_optional_session_data, cleanup_failed_launch, configure_mapped_drive,
	fman_environment, validate_launch_args, write_launch_settings,
)
from plugin_update_fixtures import seed_plugin_update_fixtures
from command_error_fixture import refresh_startup_metadata
import recording_launch
from mapped_drive import map_drive
from dispatch import dispatch
from session_select import CURRENT_FILE, clear_current, select_session
from session_reaper import (
	SESSION_FILE, close_session, fman_process_identity, kill_process,
	process_start_time, reap_stale, start_virtual_phone,
)
from session_api import api as _api, reserve_port as _reserve_port
from startup_prompts import read_startup_prompts
from startup_fixtures import wait_for_fixtures
from installer_session import run_installer
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
WINDOW_SIZE = {'width': 1280, 'height': 800}


def _root():
	# Resolved, so session paths match the canonical folders fman reports.
	return (Path(os.environ.get('TEMP') or tempfile.gettempdir()) / 'fman-ui').resolve()


def _driver_python():
	return os.environ.get('FMAN_PYTHON', sys.executable)


def _current_path():
	return _root() / CURRENT_FILE


def _read_current(session_id=None):
	return select_session(_root(), session_id, time.time())


def _write_session(session, session_root):
	write_json_atomic(Path(session_root, SESSION_FILE), session)
	current_path = _current_path()
	current_path.parent.mkdir(parents=True, exist_ok=True)
	write_json_atomic(current_path, session)


def _launched_fman_identity(pid, session):
	if session.get('launch_kind') == 'frozen':
		return fman_process_identity(
			pid, session['frozen_executable'], session.get('fman_start_time'))
	return fman_process_identity(pid)


def _clear_current(session):
	clear_current(_current_path(), session)


def _wait_for_state(session, process, log_path):
	deadline = time.monotonic() + 60
	while time.monotonic() < deadline:
		identity = _launched_fman_identity(process.pid, session)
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
	environment = fman_environment(session)
	log_path = Path(session_root) / 'fman.log'
	with log_path.open('ab') as log:
		command, working_directory = launch_command(
			session, environment, REPOSITORY_ROOT, _driver_python())
		if open_launch_folders:
			command.extend([session['left'], session['right']])
		command.extend(recording_launch.demo_arguments(session))
		process = detached_popen(
			command, cwd=str(working_directory), env=environment,
			stdout=log, stderr=subprocess.STDOUT,
		)
	session.pop('fman_pid', None)
	session.pop('fman_start_time', None)
	session['pid'] = process.pid
	session['start_time'] = process_start_time(process.pid)
	identity = _launched_fman_identity(process.pid, session)
	if identity is not None:
		session['fman_pid'], session['fman_start_time'] = identity
	_write_session(session, session_root)
	state = _wait_for_state(session, process, log_path)
	refresh_startup_metadata(session, kill_process)
	prompts = read_startup_prompts(session, _api)
	state = wait_for_fixtures(session, state, prompts, _api, open_launch_folders)
	session['startup_prompts'] = prompts
	window = _api(session, 'POST', '/v1/window',
		session.get('requested_window', WINDOW_SIZE))
	state['window'] = window
	session['window'] = window
	_write_session(session, session_root)
	return state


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
		copy_video_fixture(left, REPOSITORY_ROOT)
	if not args.right:
		make_fixture(right, now)
	if not args.left:
		make_large_folder(left, args.large, now,
			text=getattr(args, 'large_text', False))
		deep = make_deep_folder(left, args.deep)
		archive = make_archive_fixture(
			left, args.archive, include_large_file=archive_large_file)
	else:
		deep = None
		archive = None
	return left, right, mapped_fixture, virtual_phone_storage, deep, archive


def _launch(args, recording_options=None):
	(archive_large_file, core_settings, previous_version, first_start, demo,
		plugin_info_fixtures, plugin_update_fixtures, mapped_drive,
		virtual_phone) = validate_launch_args(args)
	now = time.time()
	root = _root()
	root.mkdir(parents=True, exist_ok=True)
	reap_stale(root, now)
	session_id = uuid.uuid4().hex
	session_root = root / session_id
	session_root.mkdir(parents=True, exist_ok=True)
	profile = session_root / 'profile'
	test_editor = getattr(args, 'test_editor', False)
	if test_editor:
		core_settings = with_test_editor(core_settings, session_root)
	(left, right, mapped_fixture, virtual_phone_storage, deep,
		archive) = _make_launch_fixtures(
			args, session_root, now, mapped_drive, virtual_phone,
			archive_large_file)
	port = _reserve_port()
	token_path = write_launch_settings(
		profile, port, core_settings, first_start, demo, previous_version)
	drop_source = make_drop_source(session_root)
	session = {
		'session_id': session_id, 'pid': None, 'port': port,
		'token_path': str(token_path), 'profile': str(profile),
		'left': str(left), 'right': str(right), 'first_start': first_start,
		'drop_source': str(drop_source),
		'build': describe_build(REPOSITORY_ROOT, _driver_python()).to_dict(),
	}
	session.update(recording_launch.session_fields(recording_options))
	add_optional_session_data(
		session, virtual_phone_storage, session_id, deep, archive, demo,
		plugin_info_fixtures, plugin_update_fixtures)
	if test_editor:
		session['test_editor'] = True
	try:
		session.update(launch_kind_fields(
			getattr(args, 'frozen_exe', None), session_root,
			REPOSITORY_ROOT, _driver_python()))
		if plugin_update_fixtures:
			manifest = seed_plugin_update_fixtures(profile)
			session['plugin_update_fixture_manifest'] = str(manifest)
		if virtual_phone_storage is not None:
			write_json_atomic(session_root / SESSION_FILE, session)
			start_virtual_phone(session_id, virtual_phone_storage)
		if mapped_fixture is not None:
			mapping = map_drive(mapped_fixture.parent)
			configure_mapped_drive(session, mapping, session_root)
		install_launch_extras(args, session, session_root, now, REPOSITORY_ROOT)
		_write_session(session, session_root)
		_start_fman(session, session_root)
		_write_session(session, session_root)
	except Exception as error:
		_clear_current(session)
		cleanup_error_message = cleanup_failed_launch(session, session_root)
		if cleanup_error_message is not None:
			raise RuntimeError('%s; %s' % (error, cleanup_error_message)) from error
		raise
	if recording_options is None:
		detached_popen(
			[
				sys.executable,
				str(Path(__file__).with_name('session_reaper.py')),
				str(session_root),
		], stdin=subprocess.DEVNULL,
			stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
			cwd=str(REPOSITORY_ROOT),
		)
	write_json_atomic(_current_path(), session)
	return session


def _launch_recording(options):
	"""Start demo 60 as a foreground-owned command-error fixture session."""
	return _launch(recording_launch.launch_args(), recording_options=options)


def _close_recording_session(session):
	close_session(Path(session['profile']).parent)
	_clear_current(session)


def _settle(milliseconds):
	if milliseconds:
		time.sleep(milliseconds / 1000)


def _kill_tree(pid):
	if os.name == 'nt':
		subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'],
			check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
		return
	try:
		process = psutil.Process(pid)
		processes = process.children(recursive=True) + [process]
	except psutil.Error:
		return
	for each in processes:
		try:
			each.kill()
		except psutil.Error:
			# Already gone: a short-lived child must not spare the rest.
			continue


def _run(args):
	if args.action == 'installer':
		return run_installer(args)
	if args.action == 'launch':
		return _launch(args)
	if args.action == 'record-command-error-demo':
		return recording_launch.run_recording(args, _launch_recording,
			_close_recording_session, _api, _launched_fman_identity)
	session = _read_current(getattr(args, 'session', None))
	if args.action == 'close':
		session_root = Path(session['profile']).parent
		if 'start_time' not in session and session.get('pid') is not None:
			if sys.platform == 'darwin':
				# An old PID alone may now belong to an unrelated process.
				if psutil.pid_exists(session['pid']):
					raise ValueError('Cannot establish process ownership for this session.')
			else:
				_kill_tree(session['pid'])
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
		if isinstance(result, dict) and \
				result.get('status') == 'inconclusive':
			return 1
		return 0
	except (OSError, ValueError, RuntimeError, URLError) as error:
		print(json.dumps({'error': str(error)}))
		return 1


if __name__ == '__main__':
	sys.exit(main())
