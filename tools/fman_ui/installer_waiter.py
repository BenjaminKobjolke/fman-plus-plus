"""Run the installer and persist its eventual exit code for the driver."""

import json
import os
from pathlib import Path
import psutil
import time
import subprocess
import sys
from datetime import datetime, timezone

from process_launch import detached_popen


def setup_command(setup, install_dir):
	return [str(setup), '/S', '/CurrentUser', '/D=' + str(install_dir)]


def setup_environment(environment=None):
	result = dict(os.environ if environment is None else environment)
	result['__COMPAT_LAYER'] = 'RunAsInvoker'
	return result


def start_waiter(session, save_session, repo_root, timeout_seconds=600):
	exit_path = Path(session['session_dir']) / 'installer_exit.json'
	exit_path.unlink(missing_ok=True)
	waiter = Path(__file__).with_name('installer_waiter.py')
	process = detached_popen([
		sys.executable, str(waiter), session['session_dir'],
		session['setup'], session['install_dir'], str(timeout_seconds),
	], cwd=str(repo_root))
	session['waiter_pid'] = process.pid
	session['waiter_create_time'] = psutil.Process(process.pid).create_time()
	save_session(session)
	return process


def wait_for_windows(pid, deadline, windows_for_pids, process_is_running):
	while time.monotonic() < deadline:
		windows = windows_for_pids({pid})
		if windows:
			return windows
		if not process_is_running(pid):
			break
		time.sleep(.25)
	raise RuntimeError('fman process %s did not open a visible window.' % pid)


def start_windows(session, timeout_seconds, save_session, detached_process,
		windows_for_pids, process_is_running):
	install_dir = Path(session['install_dir'])
	exe = install_dir / 'fman.exe'
	deadline = time.monotonic() + timeout_seconds
	for _ in range(session['windows_requested']):
		process = detached_process(
			[str(exe), '--new-instance', session['left'], session['right']],
			cwd=str(install_dir))
		created = psutil.Process(process.pid).create_time()
		opened = wait_for_windows(
			process.pid, deadline, windows_for_pids, process_is_running)
		session['windows'].append({
			'pid': process.pid, 'create_time': created,
			'title': opened[0].title,
		})
		save_session(session)
	return session['windows']


def discover_setup_pid(session, save_session):
	if session.get('setup_pid') or not session.get('waiter_pid'):
		return
	try:
		waiter = psutil.Process(session['waiter_pid'])
		children = waiter.children()
		setup_path = os.path.normcase(os.path.abspath(session['setup']))
		for child in children:
			try:
				if os.path.normcase(os.path.abspath(child.exe())) == setup_path:
					session['setup_pid'] = child.pid
					session['setup_create_time'] = child.create_time()
					save_session(session)
					return
			except (psutil.NoSuchProcess, psutil.AccessDenied):
				continue
	except (psutil.NoSuchProcess, psutil.AccessDenied):
		pass


def exit_result(session):
	path = Path(session['session_dir']) / 'installer_exit.json'
	try:
		return json.loads(path.read_text(encoding='utf-8'))
	except FileNotFoundError:
		return None


def run(session_dir, setup, install_dir, timeout_seconds=600):
	session_dir = Path(session_dir)
	result_path = session_dir / 'installer_exit.json'
	try:
		result = subprocess.run(
			setup_command(setup, install_dir),
			env=setup_environment(), timeout=timeout_seconds, check=False)
		data = {'exit_code': result.returncode}
	except subprocess.TimeoutExpired:
		data = {'exit_code': None, 'error': 'timeout'}
	except OSError as error:
		data = {'exit_code': None, 'error': str(error)}
	data['ended_at'] = datetime.now(timezone.utc).timestamp()
	result_path.write_text(json.dumps(data), encoding='utf-8')
	return data


def main(argv=None):
	argv = sys.argv[1:] if argv is None else argv
	if len(argv) not in (3, 4):
		raise SystemExit(
			'usage: installer_waiter <session_dir> <setup> <install_dir> '
			'[timeout_seconds]')
	if len(argv) == 4:
		argv[3] = int(argv[3])
	run(*argv)
	return 0


if __name__ == '__main__':
	sys.exit(main())
