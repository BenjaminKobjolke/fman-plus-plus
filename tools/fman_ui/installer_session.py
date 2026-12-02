"""Run an isolated per-user fman installer update check."""

import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import uuid

from fixtures import make_fixture
from installer_snapshot import (
	FMAN_KEY, UserInstallSnapshot, WindowsUserRegistry,
	restore_snapshot, take_snapshot,
)
from installer_processes import (
	fman_processes as processes_in_app, kill_app_processes,
	process_is_running, terminate,
)
from native_dialogs import (
	click_dialog_button, close_window as close_native_window,
	dialogs_for_process, read_file_version, windows_for_pids,
)
from process_launch import detached_popen
from installer_waiter import (
	discover_setup_pid as _discover_setup_pid,
	exit_result as _exit_result,
	start_waiter as _start_waiter,
	start_windows as _start_windows_impl,
)


SESSION_ROOT = (
	Path(os.environ.get('TEMP') or tempfile.gettempdir()) / 'fman-ui' / 'installer'
)
SESSION_FILE = SESSION_ROOT / 'installer.json'
SENTINEL_NAME = 'fman_ui_installer_sentinel.txt'
SETUP_TIMEOUT_SECONDS = 300
WINDOW_TIMEOUT_SECONDS = 60
registry = None


def _registry():
	return registry or WindowsUserRegistry()


def _repo_root():
	return Path(__file__).resolve().parents[2]


def _setup_path(setup=None):
	path = Path(setup) if setup else _repo_root() / 'target' / 'fmanSetup.exe'
	return path.resolve()


def _load_session():
	try:
		return json.loads(SESSION_FILE.read_text(encoding='utf-8'))
	except FileNotFoundError as error:
		raise RuntimeError('No installer session is active.') from error


def _save_session(session):
	SESSION_ROOT.mkdir(parents=True, exist_ok=True)
	SESSION_FILE.write_text(json.dumps(session, indent=2), encoding='utf-8')


def prepare_profile(app_dir):
	app_dir = Path(app_dir)
	(app_dir / 'portable.txt').write_text('', encoding='utf-8')
	local = app_dir / 'Data' / 'Local'
	local.mkdir(parents=True, exist_ok=True)
	(local / 'Settings.json').write_text(json.dumps({
		'single_instance': False, 'error_reports': False,
		'usage_metrics': False,
	}, indent=2), encoding='utf-8')
	(local / 'Session.json').write_text(json.dumps({'panes': [{}, {}]}, indent=2),
		encoding='utf-8')
	sentinel = app_dir / 'Plugins' / 'Core' / SENTINEL_NAME
	sentinel.parent.mkdir(parents=True, exist_ok=True)
	sentinel.write_text('throwaway installer sentinel\n', encoding='utf-8')
	return sentinel


def _start_windows(session):
	return _start_windows_impl(
		session, WINDOW_TIMEOUT_SECONDS, _save_session, detached_popen,
		windows_for_pids, process_is_running)


def launch(setup=None, windows=2):
	if os.name != 'nt':
		raise RuntimeError('The installer session is available only on Windows.')
	if SESSION_FILE.exists():
		cleanup()
	setup = _setup_path(setup)
	if not setup.is_file():
		raise FileNotFoundError('Windows installer does not exist: %s' % setup)
	user_registry = _registry()
	if user_registry.key_exists(FMAN_KEY):
		raise RuntimeError(
			'Refusing installer check because HKCU\\Software\\fman already exists.')
	if not 1 <= windows <= 4:
		raise ValueError('--windows must be between 1 and 4.')
	install_id = uuid.uuid4().hex
	session_dir = SESSION_ROOT / install_id
	install_dir = session_dir / 'app'
	left, right = session_dir / 'left', session_dir / 'right'
	snapshot = take_snapshot(user_registry)
	session = {
		'session_dir': str(session_dir), 'install_dir': str(install_dir),
		'setup': str(setup), 'snapshot': snapshot.to_dict(),
		'left': str(left), 'right': str(right), 'windows': [],
		'windows_requested': windows, 'phase': 'setup',
		'setup_pid': None, 'waiter_pid': None,
		'setup_started_at': None, 'update_started_at': None,
	}
	_save_session(session)
	try:
		session_dir.mkdir(parents=True, exist_ok=True)
		make_fixture(left, time.time())
		make_fixture(right, time.time())
		session['setup_started_at'] = time.time()
		_save_session(session)
		_start_waiter(session, _save_session, _repo_root(), SETUP_TIMEOUT_SECONDS)
		return {
			'install_dir': str(install_dir),
			'waiter_pid': session['waiter_pid'],
			'windows_requested': windows,
		}
	except Exception:
		cleanup()
		raise


def _close_first_window(session):
	if not session['windows']:
		return
	first = session['windows'][0]
	for window in windows_for_pids({first['pid']}):
		close_native_window(window.hwnd)
	deadline = time.monotonic() + 15
	while time.monotonic() < deadline and process_is_running(first['pid']):
		time.sleep(.25)
	if process_is_running(first['pid']):
		raise RuntimeError('The first fman window did not close within 15 seconds.')


def update():
	session = _load_session()
	if session.get('phase') == 'setup':
		raise RuntimeError(
			'Initial installer setup must succeed and fman must start before update.')
	_close_first_window(session)
	session['phase'] = 'update'
	session['update_started_at'] = time.time()
	session['setup_pid'] = None
	session['setup_create_time'] = None
	process = _start_waiter(session, _save_session, _repo_root())
	return {
		'waiter_pid': process.pid,
		'update_started_at': session['update_started_at'],
	}


def start():
	session = _load_session()
	if session.get('phase') != 'setup':
		raise RuntimeError('No initial installer setup is waiting to start fman.')
	exit_result = _exit_result(session)
	if exit_result is None or exit_result.get('exit_code') != 0:
		raise RuntimeError(
			'Initial installer setup has not completed successfully.')
	try:
		sentinel = prepare_profile(session['install_dir'])
		session['windows'] = _start_windows(session)
		session['phase'] = 'started'
		session['started_at'] = time.time()
		_save_session(session)
		exe = Path(session['install_dir']) / 'fman.exe'
		return {
			'install_dir': session['install_dir'],
			'version': read_file_version(exe),
			'sentinel_present': sentinel.is_file(),
			'windows': session['windows'],
		}
	except Exception:
		cleanup()
		raise


def state():
	session = _load_session()
	_discover_setup_pid(session, _save_session)
	exit_result = _exit_result(session)
	waiter_running = bool(session.get('waiter_pid')
		and process_is_running(session['waiter_pid']))
	started = session.get('setup_started_at') if session.get('phase') == 'setup' \
		else session.get('update_started_at')
	setup_pid = session.get('setup_pid')
	dialogs = dialogs_for_process(setup_pid) if setup_pid else []
	app = Path(session['install_dir'])
	sentinel = app / 'Plugins' / 'Core' / SENTINEL_NAME
	exe = app / 'fman.exe'
	return {
		'installer': {
			'phase': session.get('phase', 'update'),
			'running': bool(
				session.get('waiter_pid') and waiter_running and exit_result is None),
			'elapsed_seconds': max(0, time.time() - started) if started else None,
			'exit_code': None if exit_result is None else exit_result.get('exit_code'),
			'error': None if exit_result is None else exit_result.get('error'),
		},
		'message_box': dialogs[0].to_dict() if dialogs else None,
		'install': {
			'version': read_file_version(exe) if exe.is_file() else None,
			'sentinel_present': sentinel.is_file(),
		},
		'fman_processes': processes_in_app(session),
	}


def close_window(index=0):
	processes = processes_in_app(_load_session())
	if index < 0 or index >= len(processes):
		raise ValueError('No fman process at index %s.' % index)
	windows = windows_for_pids({processes[index]['pid']})
	if not windows:
		raise RuntimeError('The selected fman process has no visible window.')
	close_native_window(windows[0].hwnd)
	return {'closed_pid': processes[index]['pid'], 'title': windows[0].title}


def answer(choice):
	if choice not in ('retry', 'cancel'):
		raise ValueError('Installer answer must be retry or cancel.')
	session = _load_session()
	_discover_setup_pid(session, _save_session)
	dialogs = dialogs_for_process(session.get('setup_pid')) \
		if session.get('setup_pid') else []
	if not dialogs:
		raise RuntimeError(
			'No installer dialog is open for the recorded setup process.')
	control_id = 4 if choice == 'retry' else 2
	button = click_dialog_button(dialogs[0], control_id)
	return {
		'choice': choice, 'button': button.to_dict(),
		'dialog': dialogs[0].to_dict(),
	}


def cleanup():
	try:
		session = _load_session()
	except RuntimeError:
		return {'cleaned': False}
	_discover_setup_pid(session, _save_session)
	install_dir = session.get('install_dir')
	if install_dir:
		kill_app_processes(install_dir)
	for key, time_key in (('setup_pid', 'setup_create_time'),
			('waiter_pid', 'waiter_create_time')):
		if session.get(key):
			terminate(session[key], session.get(time_key))
	snapshot = UserInstallSnapshot.from_dict(session['snapshot'])
	restored = restore_snapshot(snapshot, _registry())
	session_dir = Path(session['session_dir'])
	if session_dir.exists():
		try:
			shutil.rmtree(session_dir)
		except OSError:
			time.sleep(1)
			shutil.rmtree(session_dir)
	SESSION_FILE.unlink(missing_ok=True)
	return {'cleaned': True, **restored}


def run_installer(args):
	if args.installer_action == 'launch':
		return launch(args.setup, args.windows)
	if args.installer_action == 'start':
		return start()
	if args.installer_action == 'update':
		return update()
	if args.installer_action == 'state':
		return state()
	if args.installer_action == 'close-window':
		return close_window(args.index)
	if args.installer_action == 'answer':
		return answer(args.choice)
	return cleanup()
