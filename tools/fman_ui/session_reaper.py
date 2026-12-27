"""Close abandoned fman UI test sessions after their driver stops using them."""

from dataclasses import replace
from functools import partial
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
from launch_cleanup import LaunchCleanupPolicy, StaleSweep, StaleSweepResult
from mapped_drive import unmap_session_drive
from session_cleanup import (
	SESSION_FILE as SESSION_FILE, CleanupMode, SessionCleanup, cleanup_target,
)
from session_cleanup_diagnostics import save_cleanup_failure
from session_cleanup_lock import SessionCleanupBusy
from session_folder import (
	is_linked_session_folder, remove_session_folder as remove_session_folder,
	session_folder_missing as session_folder_missing,
)


IDLE_LIMIT_SECONDS = 30 * 60
WATCH_INTERVAL_SECONDS = 30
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
	try:
		launch_args = process.cmdline()[1:]
	except psutil.Error:
		return None
	# A Windows virtualenv launcher forwards its command line to fman's
	# interpreter. Other Python descendants can belong to app helpers.
	for child in children:
		try:
			if (Path(child.exe()).name.lower() in ('python.exe', 'pythonw.exe')
					and launch_args and child.cmdline()[1:] == launch_args):
				return child.pid, child.create_time()
		except psutil.Error:
			continue
	return None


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


def close_session(session_root: Path, *,
		limits: CleanupLimits = DEFAULT_CLEANUP_LIMITS) -> int:
	"""Clean up a session and return the number of owned Recycle Bin removals."""
	return close_session_result(session_root, limits=limits).removed_entries


def close_session_result(session_root: Path, mode: CleanupMode = CleanupMode.INTERNAL,
		*, stale_at: float | None = None,
		limits: CleanupLimits = DEFAULT_CLEANUP_LIMITS,
		launch_sweep: StaleSweep | None = None) -> SessionCleanup:
	"""Run the same cleanup for commands and automatic reaping."""
	stale = None if stale_at is None else partial(is_stale, now=stale_at)
	clean = partial(_clean_resources, limits=limits)
	if launch_sweep is not None:
		clean = partial(clean, launch_sweep=launch_sweep)
	return cleanup_target(Path(session_root), clean, mode=mode, stale=stale)


def _clean_resources(session_root: Path, session: dict, limits: CleanupLimits,
		launch_sweep: StaleSweep | None = None) -> int:
	worker_limits = limits if launch_sweep is None else launch_sweep.limit(limits)
	stages = CleanupStages(worker_limits)
	removed = 0
	try:
		_stop_session_process(session)
		_stop_session_phone(session_root, session)
		if session:
			_unmap_session_drive(session_root, session, limits)
		recycled = stages.clean_recycle_bin(session_root)
		removed = recycled.removed_entries
		if launch_sweep is not None:
			launch_sweep.charge(recycled)
		stages.remove_session_directory(session_root)
	except CleanupStageError as error:
		if launch_sweep is not None:
			launch_sweep.charge(error.result)
		if removed:
			error.result = replace(error.result, removed_entries=removed)
		save_cleanup_failure(session_root / SESSION_FILE, session, error)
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


def reap_stale(root: Path, now: float, *,
		launch_policy: LaunchCleanupPolicy | None = None) -> StaleSweepResult:
	"""Reap stale sessions, optionally limiting and reporting launch cleanup."""
	from session_select import is_session_id

	root = Path(root)
	sweep = StaleSweep(launch_policy)
	if root.exists():
		for session_root in root.iterdir():
			# Launch diagnostics must be retryable with the driver's named close.
			if launch_policy is not None and not is_session_id(session_root.name):
				continue
			if not is_linked_session_folder(session_root) and session_root.is_dir():
				sweep.reap(session_root, partial(close_session_result, session_root,
					stale_at=now, launch_sweep=sweep if launch_policy else None))
	return sweep.result()


def watch(session_root: Path) -> None:
	session_root = Path(session_root)
	while True:
		time.sleep(WATCH_INTERVAL_SECONDS)
		try:
			result = close_session_result(session_root, stale_at=time.time())
		except SessionCleanupBusy:
			continue
		except json.JSONDecodeError:
			return
		if not result.fresh:
			return


if __name__ == '__main__':
	watch(Path(sys.argv[1]))
