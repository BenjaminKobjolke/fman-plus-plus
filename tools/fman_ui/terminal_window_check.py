"""Observe native terminal windows across one authenticated shortcut request."""

from dataclasses import asdict, dataclass
from threading import Event, Lock, Thread
import time
from typing import Literal

from fman_impl_loader import load_impl_module

_terminal_windows = load_impl_module('demo_terminal_windows')
TERMINAL_WINDOW_CLASSES = _terminal_windows.TERMINAL_WINDOW_CLASSES
TopWindow = _terminal_windows.TopWindow
enumerate_top_windows = _terminal_windows.enumerate_top_windows


@dataclass(frozen=True)
class WindowObservation:
	hwnd: int
	class_name: str
	process_id: int
	first_seen_ms: int
	last_seen_ms: int


@dataclass(frozen=True)
class TerminalWindowResult:
	status: Literal['detected', 'not_observed', 'inconclusive']
	session_id: str
	key: str
	target_pid: int
	target_created: float
	requested_duration_ms: int
	actual_duration_ms: int
	interval_ms: int
	sample_count: int
	baseline: tuple[TopWindow, ...]
	new_terminals: tuple[WindowObservation, ...]
	other_new_windows: tuple[WindowObservation, ...]
	truncated: bool
	error: str | None

	def to_dict(self):
		data = asdict(self)
		return data


def observe_terminal_windows(input_key, *, target_pid, target_created,
		target_identity, duration_ms, interval_ms, visible_fman_hwnd,
		session_id='', key=''):
	baseline = []
	try:
		baseline = enumerate_top_windows()
		if not any(w.hwnd == visible_fman_hwnd and w.process_id == target_pid
				for w in baseline):
			raise OSError('Target fman window is not visible in this desktop.')
		if target_identity() != (target_pid, target_created):
			raise OSError('Target fman process identity changed.')
	except Exception as exc:
		return TerminalWindowResult('inconclusive', session_id, key, target_pid,
			target_created, duration_ms, 0, interval_ms, 0, tuple(baseline),
			(), (), False, str(exc))
	started = time.monotonic()
	deadline = started + duration_ms / 1000
	stop = Event()
	ready = Event()
	lock = Lock()
	seen = {}
	count = 0
	overflow = False
	observation_error = None
	baseline_identity = {(w.hwnd, w.process_id, w.class_name) for w in baseline}
	def sample():
		nonlocal count, overflow, observation_error
		while not stop.is_set() and time.monotonic() <= deadline:
			try:
				windows = enumerate_top_windows()
				now = int((time.monotonic() - started) * 1000)
				with lock:
					count += 1
					for window in windows:
						identity = (window.hwnd, window.process_id,
							window.class_name)
						if identity in baseline_identity:
							continue
						if identity in seen:
							seen[identity][2] = now
						elif len(seen) < 256:
							seen[identity] = [window, now, now]
						else:
							overflow = True
			except Exception as exc:
				with lock:
					observation_error = str(exc)
				ready.set()
				return
			ready.set()
			stop.wait(min(interval_ms / 1000,
				max(0, deadline - time.monotonic())))
	worker = Thread(target=sample, name='terminal-window-observer', daemon=False)
	worker.start()
	ready.wait()
	input_error = None
	input_completed = None
	try:
		if observation_error is not None:
			raise OSError(observation_error)
		if target_identity() != (target_pid, target_created):
			raise OSError('Target fman process identity changed before input.')
		input_key()
		input_completed = time.monotonic()
	except Exception as exc:
		input_error = str(exc)
	finally:
		remaining = max(0, deadline - time.monotonic())
		stop.wait(remaining)
		stop.set()
		worker.join()
	actual = max(0, round((time.monotonic() - started) * 1000))
	target_error = None
	try:
		if target_identity() != (target_pid, target_created):
			target_error = 'Target fman process identity changed during observation.'
	except Exception as exc:
		target_error = str(exc)
	terminal, other = [], []
	with lock:
		observations = list(seen.values())
		complete_error = observation_error
		truncated = overflow
	for window, first, last in observations:
		item = WindowObservation(window.hwnd, window.class_name, window.process_id,
			first, last)
		(terminal if window.class_name in TERMINAL_WINDOW_CLASSES else other).append(item)
	error = input_error or target_error or complete_error
	input_in_interval = input_completed is not None and input_completed <= deadline
	complete = (error is None and not truncated and count > 0
		and actual >= duration_ms and input_in_interval)
	status = 'inconclusive'
	if complete:
		if terminal:
			status = 'detected'
		elif not other:
			status = 'not_observed'
	if error is None:
		if truncated:
			error = 'Observation storage exceeded 256 new top-level windows.'
		elif not count:
			error = 'No window samples were collected.'
		elif not input_in_interval:
			error = 'Shortcut request completed outside the observation interval.'
		elif actual < duration_ms:
			error = 'Observation ended before the requested duration.'
		elif other:
			error = 'Unclassified new top-level windows were observed.'
	return TerminalWindowResult(status, session_id, key, target_pid,
		target_created, duration_ms,
		actual, interval_ms, count, tuple(baseline), tuple(terminal), tuple(other),
		truncated, error)
