"""Native mpv player setup and playback readout helpers."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class VideoPlaybackState:
	loaded: bool
	paused: Optional[bool]
	position: Optional[float]
	duration: Optional[float]


def format_time(seconds):
	if seconds is None or seconds < 0:
		seconds = 0
	seconds = int(seconds)
	hours, remainder = divmod(seconds, 3600)
	minutes, secs = divmod(remainder, 60)
	if hours:
		return '%d:%02d:%02d' % (hours, minutes, secs)
	return '%d:%02d' % (minutes, secs)


def create_player(mpv_module, window_id, errors):
	player = mpv_module.MPV(
		wid=str(int(window_id)),
		input_default_bindings=False,
		input_vo_keyboard=False,
		osc=False,
		# Keep the last frame and playback properties available at EOF.
		keep_open='yes',
	)
	try:
		@player.event_callback('end-file')
		def on_end_file(event):
			# libmpv calls this on its own thread. The pane's Qt timer consumes
			# the error so closing the viewer cannot deadlock player termination.
			if event.data.reason == mpv_module.MpvEventEndFile.ERROR:
				errors.put(mpv_module.ErrorCode.human_readable(event.data.error))
	except Exception:
		player.terminate()
		raise
	return player
