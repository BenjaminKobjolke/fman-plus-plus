"""Close abandoned fman UI test sessions after their driver stops using them."""

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time

import psutil

from atomic_files import write_json_atomic

from mapped_drive import unmap_session_drive
from recycle_cleanup import cleanup_session


IDLE_LIMIT_SECONDS = 30 * 60
WATCH_INTERVAL_SECONDS = 30
SESSION_FILE = 'session.json'
RESTART_MARKER = 'restarting'
RESTART_GRACE_SECONDS = 120
VIRTUAL_MTP_ROOT = (
	Path(__file__).resolve().parents[2].parent / 'virtual-mtp-device')
VIRTUAL_MTP_START = VIRTUAL_MTP_ROOT / 'start.bat'
VIRTUAL_MTP_STOP = VIRTUAL_MTP_ROOT / 'stop.bat'


def session_folder_missing(session_root: Path) -> bool:
	"""Check absence without treating an inaccessible root as missing."""
	try:
		session_root.lstat()
	except FileNotFoundError:
		return True
	return False


def remove_session_folder(session_root: Path) -> None:
	def on_remove_error(function, path, error):
		if function not in (os.unlink, os.rmdir) or not isinstance(
				error, PermissionError):
			raise error
		mode = os.lstat(path).st_mode | stat.S_IWRITE
		os.chmod(path, mode, follow_symlinks=False)
		function(path)

	try:
		shutil.rmtree(session_root, onexc=on_remove_error)
	except FileNotFoundError:
		if not session_folder_missing(session_root):
			raise


def _run_virtual_mtp(command: Path, session_id: str, storage: Path | None = None):
	arguments = ['cmd', '/c', str(command), session_id]
	if storage is not None:
		arguments.append(str(storage))
	try:
		return subprocess.run(arguments, cwd=str(VIRTUAL_MTP_ROOT), check=True,
			capture_output=True, text=True, timeout=120)
	except (OSError, subprocess.CalledProcessError,
		subprocess.TimeoutExpired) as error:
		output = getattr(error, 'stderr', None) or getattr(error, 'stdout', None)
		detail = output.strip() if output else str(error)
		operation = 'start' if command == VIRTUAL_MTP_START else 'stop'
		raise RuntimeError(
			'Virtual phone %s failed for session %s: %s' % (
				operation, session_id, detail)) from error


def start_virtual_phone(session_id: str, storage: Path):
	return _run_virtual_mtp(VIRTUAL_MTP_START, session_id, Path(storage))


def stop_virtual_phone(virtual_phone: dict):
	return _run_virtual_mtp(VIRTUAL_MTP_STOP, virtual_phone['session_id'])


def process_start_time(pid):
	return psutil.Process(pid).create_time()


def _frozen_identity(candidates, frozen_executable, expected_start_time):
	expected_path = os.path.normcase(os.path.abspath(str(frozen_executable)))
	for candidate in candidates:
		try:
			candidate_path = os.path.normcase(os.path.abspath(candidate.exe()))
			start_time = candidate.create_time()
		except psutil.Error:
			continue
		if candidate_path != expected_path:
			continue
		if expected_start_time is not None and abs(
				start_time - expected_start_time) > 1:
			return None
		return candidate.pid, start_time
	return None


def fman_process_identity(
	pid, frozen_executable=None, expected_start_time=None,
):
	"""Return the owned fman process identity for checkout or frozen launch."""
	try:
		process = psutil.Process(pid)
		children = process.children(recursive=True)
	except psutil.NoSuchProcess:
		return None
	if frozen_executable is not None:
		return _frozen_identity(
			(process, *children), frozen_executable, expected_start_time)
	python_children = []
	for child in children:
		try:
			if Path(child.exe()).name.lower() in ('python.exe', 'pythonw.exe'):
				python_children.append((child.pid, child.create_time()))
		except psutil.Error:
			continue
	if not python_children:
		return None
	return python_children[-1]


def kill_process(pid, start_time):
	try:
		process = psutil.Process(pid)
		if abs(process.create_time() - start_time) > 1:
			return
		processes = process.children(recursive=True) + [process]
	except psutil.NoSuchProcess:
		return

	for item in processes:
		try:
			item.kill()
		except psutil.NoSuchProcess:
			pass
	_, alive = psutil.wait_procs(processes, timeout=5)
	if alive:
		pids = ', '.join(str(item.pid) for item in alive)
		raise RuntimeError('Could not stop owned fman processes: %s' % pids)


def _read_session_metadata(session_file):
	try:
		return json.loads(session_file.read_text(encoding='utf-8'))
	except json.JSONDecodeError as error:
		raise RuntimeError('Could not read session metadata %s: %s' % (
			session_file, error)) from error


def _close_session_resources(session_file: Path, selected: dict | None) -> None:
	try:
		session = _read_session_metadata(session_file)
	except FileNotFoundError:
		if not session_folder_missing(session_file.parent):
			raise
		if selected is None:
			return
		session = selected
	pid = session.get('fman_pid', session.get('pid'))
	start_time = session.get('fman_start_time', session.get('start_time'))
	if pid is not None and start_time is not None:
		try:
			kill_process(pid, start_time)
		except Exception as error:
			session['cleanup_error'] = str(error)
			write_json_atomic(session_file, session)
			raise
	if 'virtual_phone' in session:
		try:
			stop_virtual_phone(session['virtual_phone'])
		except RuntimeError as error:
			session['virtual_phone_cleanup_error'] = str(error)
			write_json_atomic(session_file, session)
			raise
	try:
		unmap_session_drive(session)
	except OSError:
		pass


def close_session(session_root: Path, selected: dict | None = None) -> int:
	"""Clean up a session; `selected` owns its resources if the root is gone."""
	session_root = Path(session_root).resolve()
	session_file = session_root / SESSION_FILE
	if session_file.exists() or (
			selected is not None and session_folder_missing(session_root)):
		_close_session_resources(session_file, selected)
	try:
		removed = cleanup_session(session_root)
	except OSError:
		removed = 0
	try:
		remove_session_folder(session_root)
	except OSError as error:
		try:
			session = json.loads(session_file.read_text(encoding='utf-8'))
		except FileNotFoundError:
			pass
		else:
			session['cleanup_error'] = str(error)
			write_json_atomic(session_file, session)
		raise RuntimeError(
			'Could not remove fman session directory %s: %s' % (
				session_root, error)) from error
	return removed


def is_stale(session_root, now):
	session_root = Path(session_root)
	restart_marker = session_root / RESTART_MARKER
	if restart_marker.exists() and now - restart_marker.stat().st_mtime < \
			RESTART_GRACE_SECONDS:
		return False
	session_file = session_root / SESSION_FILE
	if not session_file.exists():
		return now - session_root.stat().st_mtime > IDLE_LIMIT_SECONDS
	if now - session_file.stat().st_mtime > IDLE_LIMIT_SECONDS:
		return True
	session = json.loads(session_file.read_text(encoding='utf-8'))
	if 'pid' not in session or 'start_time' not in session:
		return True
	pid = session.get('fman_pid', session['pid'])
	start_time = session.get('fman_start_time', session['start_time'])
	try:
		return abs(psutil.Process(pid).create_time() - start_time) > 1
	except psutil.NoSuchProcess:
		return True


def reap_stale(root, now):
	root = Path(root)
	if not root.exists():
		return
	for session_root in root.iterdir():
		if not session_root.is_dir():
			continue
		try:
			stale = is_stale(session_root, now)
			if stale:
				try:
					close_session(session_root)
				except json.JSONDecodeError:
					continue
				except RuntimeError as error:
					if isinstance(error.__cause__, (
							json.JSONDecodeError, PermissionError)):
						continue
					raise
		except json.JSONDecodeError:
			continue


def watch(session_root):
	session_root = Path(session_root)
	while session_root.exists():
		time.sleep(WATCH_INTERVAL_SECONDS)
		if session_root.exists():
			try:
				stale = is_stale(session_root, time.time())
			except json.JSONDecodeError:
				return
			if stale:
				close_session(session_root)
				return


if __name__ == '__main__':
	watch(Path(sys.argv[1]))
