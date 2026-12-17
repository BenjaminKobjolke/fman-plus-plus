"""Observe native terminal windows across one authenticated shortcut request."""

from dataclasses import asdict, dataclass
import time
from threading import Event, Thread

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
	status: str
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
		target_identity, duration_ms, interval_ms, visible_fman_hwnd):
	started = time.monotonic()
	baseline = []
	seen = {}
	count = 0
	error = None
	try:
		baseline = enumerate_top_windows()
		if not any(w.hwnd == visible_fman_hwnd and w.process_id == target_pid
				for w in baseline):
			raise OSError('Target fman window is not visible in this desktop.')
		if target_identity() != (target_pid, target_created):
			raise OSError('Target fman process identity changed.')
	except Exception as exc:
		return TerminalWindowResult('inconclusive', target_pid, target_created,
			duration_ms, 0, interval_ms, 0, tuple(baseline), (), (), False,
			str(exc))
	stop = Event()
	start = Event()
	baseline_identity = {(w.hwnd, w.process_id, w.class_name) for w in baseline}
	def sample():
		nonlocal count
		start.set()
		while not stop.is_set():
			try:
				windows = enumerate_top_windows()
				now = int((time.monotonic() - started) * 1000)
				count += 1
				for window in windows:
					identity = (window.hwnd, window.process_id, window.class_name)
					if identity in baseline_identity:
						continue
					if identity in seen:
						seen[identity][2] = now
					elif len(seen) < 256:
						seen[identity] = [window, now, now]
					else:
						nonlocal_overflow[0] = True
			except Exception as exc:
				nonlocal_error[0] = str(exc)
				stop.set()
				return
			stop.wait(interval_ms / 1000)
	nonlocal_overflow = [False]
	nonlocal_error = [None]
	worker = Thread(target=sample, daemon=False)
	worker.start()
	start.wait()
	input_error = None
	try:
		input_key()
	except Exception as exc:
		input_error = str(exc)
	finally:
		remaining = max(0, duration_ms / 1000 - (time.monotonic() - started))
		stop.wait(remaining)
		stop.set()
		worker.join()
	actual = int((time.monotonic() - started) * 1000)
	terminal, other = [], []
	for window, first, last in seen.values():
		item = WindowObservation(window.hwnd, window.class_name, window.process_id,
			first, last)
		(terminal if window.class_name in TERMINAL_WINDOW_CLASSES else other).append(item)
	error = input_error or nonlocal_error[0]
	status = 'detected' if terminal and error is None else (
		'not_observed' if not error and not other and not nonlocal_overflow
		and actual >= duration_ms else 'inconclusive')
	if input_error or nonlocal_error[0] or nonlocal_overflow or actual < duration_ms:
		status = 'inconclusive'
	return TerminalWindowResult(status, target_pid, target_created, duration_ms,
		actual, interval_ms, count, tuple(baseline), tuple(terminal), tuple(other),
		nonlocal_overflow[0], error or ('Observation storage overflow.' if nonlocal_overflow[0] else None))
