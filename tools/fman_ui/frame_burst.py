"""Capture screen frames while a single fman UI step runs."""

from argparse import Namespace
from dataclasses import asdict, dataclass
from pathlib import Path
import threading
import time
from typing import Any

import frame_capture


@dataclass(frozen=True)
class FrameStats:
	index: int
	mean: float
	spread: float
	delta: float | None
	path: str | None = None


@dataclass(frozen=True)
class BurstSummary:
	frame_count: int
	elapsed_ms: float
	fps: float
	brightest_frame: int | None
	brightest_mean: float | None
	largest_change_frame: int | None
	largest_change: float | None
	covered: bool


@dataclass(frozen=True)
class BurstResult:
	frames: list[FrameStats]
	summary: BurstSummary

	@classmethod
	def from_frames(cls, frames: list[FrameStats], elapsed: float,
			covered: bool) -> 'BurstResult':
		with_delta = []
		previous = None
		for frame in frames:
			delta = None if previous is None else abs(frame.mean - previous)
			with_delta.append(FrameStats(
				frame.index, frame.mean, frame.spread, delta, frame.path))
			previous = frame.mean
		brightest = max(with_delta, key=lambda frame: frame.mean, default=None)
		largest = max(with_delta,
			key=lambda frame: frame.delta if frame.delta is not None else -1,
			default=None)
		return cls(with_delta, BurstSummary(
			frame_count=len(with_delta),
			elapsed_ms=round(elapsed * 1000, 1),
			fps=round(len(with_delta) / elapsed, 1) if elapsed else 0,
			brightest_frame=brightest.index if brightest else None,
			brightest_mean=round(brightest.mean, 2) if brightest else None,
			largest_change_frame=largest.index if largest else None,
			largest_change=round(largest.delta, 2)
				if largest and largest.delta is not None else None,
			covered=covered,
		))

	def to_dict(self) -> dict[str, Any]:
		"""Return the JSON shape the driver prints."""
		return asdict(self)


def run_frames(args: Namespace, session: dict[str, Any],
		api: frame_capture.ApiCall) -> dict[str, Any]:
	"""Capture outside fman's GUI thread while its endpoint performs the step."""
	# Endpoints run on fman's GUI thread; capture here so repaint can continue.
	capture = frame_capture.prepare_capture(session, api)
	frames: list[FrameStats] = []
	images: list[frame_capture.CapturedFrame] = []
	stop = threading.Event()
	first_frame = threading.Event()
	capture_error: list[Exception] = []
	started = time.monotonic()

	def capture_loop() -> None:
		try:
			deadline = time.monotonic() + args.duration / 1000
			while (not stop.is_set() and len(frames) < args.max_frames
					and time.monotonic() < deadline):
				image = capture.grab()
				mean, spread = frame_capture.brightness_stats(
					image.bgra, image.width, image.height)
				images.append(image)
				frames.append(FrameStats(len(frames), mean, spread, None))
				first_frame.set()
				if args.interval:
					stop.wait(args.interval / 1000)
				else:
					time.sleep(0)
		except Exception as error:  # relay failures from the capture thread
			capture_error.append(error)
			first_frame.set()

	thread = threading.Thread(target=capture_loop, name='fman-frame-capture')
	capture.set_topmost(True)
	try:
		thread.start()
		if not first_frame.wait(2):
			raise RuntimeError('Frame capture did not produce its first frame.')
		if capture_error:
			raise capture_error[0]
		_perform_step(args, capture.hwnd, session, api)
		thread.join()
	finally:
		stop.set()
		if thread.is_alive():
			thread.join()
		capture.set_topmost(False)
	if capture_error:
		raise capture_error[0]

	elapsed = max(time.monotonic() - started, 0.000001)
	covered = capture.covered()
	if args.save_dir:
		_save_frames(Path(args.save_dir), frames, images)
	return BurstResult.from_frames(frames, elapsed, covered).to_dict()


def _save_frames(folder: Path, frames: list[FrameStats],
		images: list[frame_capture.CapturedFrame]) -> None:
	"""Write each frame as a PNG and record its path in place."""
	folder.mkdir(parents=True, exist_ok=True)
	for frame, image in zip(frames, images):
		path = folder / ('frame-%04d.png' % frame.index)
		path.write_bytes(frame_capture.write_png(
			image.width, image.height, image.bgra))
		frames[frame.index] = FrameStats(
			frame.index, frame.mean, frame.spread, None, str(path.resolve()))


def _perform_step(args: Namespace, hwnd: int, session: dict[str, Any],
		api: frame_capture.ApiCall) -> None:
	if args.keys:
		# Keep capture active while the fman endpoint delivers the requested chords.
		api(session, 'POST', '/v1/keys', {'keys': args.keys})
		return
	api(session, 'POST', '/v1/command', {
		'name': 'minimize', 'args': {}, 'pane': 0,
	})
	time.sleep(args.minimized_wait / 1000)
	frame_capture.restore_window(hwnd)
