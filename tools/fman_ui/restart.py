"""Stop and restart an isolated fman process without deleting its profile."""

from pathlib import Path
import sys
import time
from urllib.error import URLError

import psutil

from global_hotkey_models import ProcessIdentity, ShutdownObservation
from session_reaper import (
	RESTART_MARKER, kill_process,
)
from session_select import refresh_current


QUIT_TIMEOUT_SECONDS = 15


def clear_restart_marker(session_root):
	(Path(session_root) / RESTART_MARKER).unlink(missing_ok=True)


def _process_is_running(pid, start_time):
	try:
		process = psutil.Process(pid)
		return abs(process.create_time() - start_time) <= 1
	except psutil.NoSuchProcess:
		return False


def _process_identity(session):
	return ProcessIdentity(
		session.get('fman_pid', session['pid']),
		session.get('fman_start_time', session['start_time']))


def _wait_for_exit(session):
	"""Wait for fman to exit; return True when it had to be killed."""
	process = _process_identity(session)
	deadline = time.monotonic() + QUIT_TIMEOUT_SECONDS
	while time.monotonic() < deadline:
		if not _process_is_running(process.pid, process.created):
			return False
		time.sleep(.25)
	if _process_is_running(process.pid, process.created):
		kill_process(process.pid, process.created)
		return True
	return False


class _ExitCodeReader:
	"""Hold a Windows process open so its exit code outlives it."""

	def __init__(self, process: ProcessIdentity) -> None:
		self._handle = None
		if sys.platform != 'win32':
			return
		import pywintypes
		import win32api
		import win32con
		try:
			self._handle = win32api.OpenProcess(
				win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, process.pid)
		except pywintypes.error:
			return
		# Checked after opening: the open handle keeps the PID from being reused.
		if not _process_is_running(process.pid, process.created):
			self.close()

	def read(self) -> int | None:
		"""Return the exit code, or None while it is unknown."""
		if self._handle is None:
			return None
		import win32con
		import win32process
		code = win32process.GetExitCodeProcess(self._handle)
		return None if code == win32con.STILL_ACTIVE else code

	def close(self) -> None:
		if self._handle is not None:
			self._handle.Close()
			self._handle = None


def observe_stop(session, api) -> ShutdownObservation:
	"""Ask fman to quit, stop it after the timeout, and report how it ended."""
	(Path(session['profile']).parent / RESTART_MARKER).touch()
	process = _process_identity(session)
	exit_code = _ExitCodeReader(process)
	try:
		request_error = None
		started = time.monotonic()
		try:
			api(session, 'POST', '/v1/command', {
				'name': 'quit', 'args': {}, 'pane': 0,
			})
		except (OSError, RuntimeError, URLError) as error:
			request_error = str(error)
		forced = _wait_for_exit(session)
		return ShutdownObservation(
			process, time.monotonic() - started, exit_code.read(),
			request_error, forced)
	finally:
		exit_code.close()


def stop_for_restart(session, api) -> Path:
	observe_stop(session, api)
	return Path(session['profile']).parent


def restart_session(session, api, start_fman, current_path, on_stopped=None):
	"""Restart fman; on_stopped gets the shutdown while no fman is running."""
	session_root = Path(session['profile']).parent
	try:
		shutdown = observe_stop(session, api)
		if on_stopped is not None:
			on_stopped(shutdown)
		state = start_fman(session, session_root)
	finally:
		clear_restart_marker(session_root)
	refresh_current(current_path, session)
	return state
