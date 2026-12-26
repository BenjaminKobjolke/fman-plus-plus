"""Close abandoned fman UI test sessions after their driver stops using them."""

from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

from atomic_files import write_json_atomic as write_json_atomic
from cleanup_stages import (
	DEFAULT_CLEANUP_LIMITS, CleanupLimits, CleanupStage, CleanupStageError,
	CleanupStages,
)
from mapped_drive import unmap_session_drive
from session_cleanup_diagnostics import save_cleanup_failure
from session_folder import (
	is_linked_session_folder, remove_session_folder as remove_session_folder,
	session_folder_missing as session_folder_missing, validate_session_metadata,
)


IDLE_LIMIT_SECONDS = 30 * 60
WATCH_INTERVAL_SECONDS = 30
SESSION_FILE = 'session.json'
RESTART_MARKER = 'restarting'
RESTART_GRACE_SECONDS = 120
VIRTUAL_MTP_ROOT = (
	Path(__file__).resolve().parents[2].parent / 'virtual-mtp-device')
VIRTUAL_MTP_START = VIRTUAL_MTP_ROOT / 'start.bat'
VIRTUAL_MTP_STOP = VIRTUAL_MTP_ROOT / 'stop.bat'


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


def _read_session_metadata(session_file: Path) -> dict:
	try:
		session = json.loads(session_file.read_text(encoding='utf-8'))
	except json.JSONDecodeError as error:
		raise RuntimeError('Could not read session metadata %s: %s' % (
			session_file, error)) from error
	if not isinstance(session, dict):
		raise ValueError('Invalid fman UI session metadata.')
	return session


def _session_for_cleanup(session_file: Path, selected: dict | None) -> dict:
	if selected is None and session_folder_missing(session_file):
		return {}
	try:
		return _read_session_metadata(session_file)
	except FileNotFoundError:
		if not session_folder_missing(session_file.parent):
			raise
		return selected or {}


def _stop_session_process(session: dict) -> None:
	pid = session.get('fman_pid', session.get('pid'))
	start_time = session.get('fman_start_time', session.get('start_time'))
	if pid is None:
		return
	started = time.monotonic()
	if start_time is None:
		if psutil.pid_exists(pid):
			raise CleanupStageError.since(CleanupStage.FMAN_PROCESS, started,
				'could not establish process ownership')
		return
	try:
		kill_process(pid, start_time)
	except (OSError, psutil.Error, RuntimeError) as error:
		raise CleanupStageError.since(CleanupStage.FMAN_PROCESS, started,
			'could not stop owned process') from error


def _stop_session_phone(session_root: Path, session: dict) -> None:
	phone = session.get('virtual_phone')
	if phone is None:
		return
	started = time.monotonic()
	if not isinstance(phone, dict) or phone.get('session_id') != session_root.name:
		raise CleanupStageError.since(CleanupStage.VIRTUAL_PHONE, started,
			'could not establish ownership')
	try:
		stop_virtual_phone(phone)
	except RuntimeError as error:
		raise CleanupStageError.since(CleanupStage.VIRTUAL_PHONE, started,
			'could not stop owned device') from error


def _unmap_session_drive(session_root: Path, session: dict,
		limits: CleanupLimits) -> None:
	started = time.monotonic()
	mapping = session.get('mapped_drive')
	try:
		if isinstance(mapping, dict) and isinstance(path := mapping.get('path'), str) \
				and not Path(path).resolve().is_relative_to(session_root):
			raise CleanupStageError.since(CleanupStage.DRIVE_UNMAP, started,
				'could not establish ownership')
		unmap_session_drive(session, limits=limits)
	except OSError as error:
		raise CleanupStageError.since(CleanupStage.DRIVE_UNMAP, started,
			'could not disconnect owned drive') from error


def close_session(session_root: Path, selected: dict | None = None, *,
		limits: CleanupLimits = DEFAULT_CLEANUP_LIMITS) -> int:
	"""Clean up a session; `selected` owns its resources if the root is gone."""
	session_root = Path(session_root)
	if is_linked_session_folder(session_root):
		raise ValueError('Cannot clean up a linked fman UI session directory.')
	session_root = session_root.parent.resolve() / session_root.name
	session_file = session_root / SESSION_FILE
	session = _session_for_cleanup(session_file, selected)
	validate_session_metadata(session_root, session)
	stages = CleanupStages(limits)
	removed = 0
	try:
		_stop_session_process(session)
		_stop_session_phone(session_root, session)
		if session:
			_unmap_session_drive(session_root, session, limits)
		removed = stages.clean_recycle_bin(session_root).removed_entries
		stages.remove_session_directory(session_root)
	except CleanupStageError as error:
		if removed:
			error.result = replace(error.result, removed_entries=removed)
		save_cleanup_failure(session_file, session, error)
		raise
	return removed


def is_stale(session_root: Path, now: float) -> bool:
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


def _close_stale_session(session_root: Path) -> None:
	from session_select import CURRENT_FILE, clear_current
	close_session(session_root)
	clear_current(session_root.parent / CURRENT_FILE, {'session_id': session_root.name})


def reap_stale(root: Path, now: float) -> None:
	root = Path(root)
	if not root.exists():
		return
	for session_root in root.iterdir():
		if is_linked_session_folder(session_root) or not session_root.is_dir():
			continue
		try:
			if is_stale(session_root, now):
				_close_stale_session(session_root)
		except json.JSONDecodeError:
			continue
		except RuntimeError as error:
			if not isinstance(error.__cause__, (json.JSONDecodeError, PermissionError)):
				raise
		except FileNotFoundError:
			if not session_folder_missing(session_root):
				raise


def watch(session_root: Path) -> None:
	session_root = Path(session_root)
	while session_root.exists():
		time.sleep(WATCH_INTERVAL_SECONDS)
		if session_root.exists():
			try:
				stale = is_stale(session_root, time.time())
			except json.JSONDecodeError:
				return
			if stale:
				_close_stale_session(session_root)
				return


if __name__ == '__main__':
	watch(Path(sys.argv[1]))
