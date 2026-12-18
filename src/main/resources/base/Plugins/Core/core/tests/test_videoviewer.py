from core.tests.viewer_stubs import FakeSettings
from core.libmpv import LibmpvDownloadDeclined
from core.videoviewer import (
	VIDEO_EXTENSIONS, PaneVideoView, VideoPlaybackState, format_time,
	get_saved_mute, get_saved_volume, is_video, save_mute, save_volume,
	show_video_viewer,
)
from unittest import TestCase
from unittest.mock import Mock, patch

from queue import SimpleQueue
import sys
from types import SimpleNamespace


class PlaybackStateTest(TestCase):
	def test_empty_before_player_is_created(self):
		view = SimpleNamespace(_player=None)
		self.assertEqual(
			VideoPlaybackState(False, None, None, None),
			PaneVideoView.playback_state(view),
		)

	def test_reads_pause_position_and_duration_from_player(self):
		player = SimpleNamespace(
			pause=False, time_pos=12.5, duration=30.0,
		)
		view = SimpleNamespace(_player=player)
		self.assertEqual(
			VideoPlaybackState(True, False, 12.5, 30.0),
			PaneVideoView.playback_state(view),
		)

class PlaybackFailureTest(TestCase):
	def setUp(self):
		self.player = Mock()
		self.callback = None
		def register(callback):
			self.callback = callback
			return callback
		self.player.event_callback.return_value = register
		self.mpv = SimpleNamespace(
			MPV=Mock(return_value=self.player),
			MpvEventEndFile=SimpleNamespace(ERROR=4),
			ErrorCode=SimpleNamespace(human_readable=lambda code: 'Video output failed'),
		)
		self.pane = Mock()
		self.view = SimpleNamespace(
			_player=None, _playback_errors=SimpleQueue(), _muted=False,
			_surface=SimpleNamespace(winId=lambda: 1), destroyed=Mock(),
			_timer=Mock(), _time_label=Mock(), _on_close=Mock(),
			_nav=SimpleNamespace(pane=self.pane),
		)
		self.view._playback_failed = lambda message: PaneVideoView._playback_failed(
			self.view, message
		)
		self.pane.get_mounted_widget.return_value = self.view
		volume = patch('core.videoviewer.get_saved_volume', return_value=None)
		mute = patch('core.videoviewer.get_saved_mute', return_value=False)
		alert = patch('core.videoviewer.show_alert')
		for patcher in (volume, mute, alert):
			self.addCleanup(patcher.stop)
		volume.start()
		mute.start()
		self.alert = alert.start()

	def test_native_start_failure_restores_file_list(self):
		self.mpv.MPV.side_effect = RuntimeError('No video output')
		PaneVideoView.start_playback(self.view, self.mpv, '/fixture.mp4')
		self.view._on_close.assert_called_once_with()
		self.alert.assert_called_once_with('Cannot play video - No video output')

	def test_play_command_failure_keeps_player_cleanup_connected(self):
		self.player.play.side_effect = RuntimeError('Cannot open file')
		PaneVideoView.start_playback(self.view, self.mpv, '/fixture.mp4')
		self.view._on_close.assert_called_once_with()
		self.alert.assert_called_once_with('Cannot play video - Cannot open file')
		self.view.destroyed.connect.call_args.args[0]()
		self.player.terminate.assert_called_once_with()

	def test_async_playback_failure_restores_file_list(self):
		PaneVideoView.start_playback(self.view, self.mpv, '/fixture.mp4')
		self.callback(SimpleNamespace(data=SimpleNamespace(reason=4, error=-15)))
		self.view._on_close.assert_not_called()
		PaneVideoView._update_time_label(self.view)
		self.view._on_close.assert_called_once_with()
		self.alert.assert_called_once_with('Cannot play video - Video output failed')

	def test_end_of_file_is_not_a_failure(self):
		PaneVideoView.start_playback(self.view, self.mpv, '/fixture.mp4')
		self.callback(SimpleNamespace(data=SimpleNamespace(reason=0, error=0)))
		self.assertTrue(self.view._playback_errors.empty())
		self.view._on_close.assert_not_called()

	def test_failure_from_replaced_view_does_not_close_new_view(self):
		PaneVideoView.start_playback(self.view, self.mpv, '/fixture.mp4')
		self.callback(SimpleNamespace(data=SimpleNamespace(reason=4, error=-15)))
		self.pane.get_mounted_widget.return_value = object()
		PaneVideoView._update_time_label(self.view)
		self.view._on_close.assert_not_called()
		self.alert.assert_not_called()

class IsVideoTest(TestCase):
	def test_matches_every_known_video_extension(self):
		for ext in VIDEO_EXTENSIONS:
			self.assertTrue(is_video('file:///a/b/c%s' % ext))

	def test_case_insensitive(self):
		self.assertTrue(is_video('file:///a/b/c.MP4'))

	def test_non_video_extension_is_rejected(self):
		self.assertFalse(is_video('file:///a/b/c.txt'))

	def test_no_extension_is_rejected(self):
		self.assertFalse(is_video('file:///a/b/c'))

class FormatTimeTest(TestCase):
	def test_zero(self):
		self.assertEqual('0:00', format_time(0))

	def test_none_is_zero(self):
		self.assertEqual('0:00', format_time(None))

	def test_negative_is_zero(self):
		self.assertEqual('0:00', format_time(-5))

	def test_minutes_and_seconds(self):
		self.assertEqual('1:12', format_time(72))

	def test_hours_minutes_and_seconds(self):
		self.assertEqual('1:01:01', format_time(3661))

class VolumeAndMutePersistenceTest(TestCase):
	def setUp(self):
		self._settings = FakeSettings()
		patcher_get = patch('core.videoviewer.get_setting', self._settings.get)
		patcher_save = patch('core.videoviewer.save_setting', self._settings.save)
		patcher_get.start()
		patcher_save.start()
		self.addCleanup(patcher_get.stop)
		self.addCleanup(patcher_save.stop)

	def test_volume_round_trips(self):
		save_volume(50)
		self.assertEqual(50, get_saved_volume())

	def test_volume_defaults_to_none_when_nothing_saved(self):
		self.assertIsNone(get_saved_volume())

	def test_mute_defaults_to_false_when_nothing_saved(self):
		self.assertIs(False, get_saved_mute())

	def test_mute_round_trips_true(self):
		save_mute(True)
		self.assertIs(True, get_saved_mute())

class ShowVideoViewerTest(TestCase):
	def test_mac_prepares_native_library_search_before_importing_mpv(self):
		mpv = SimpleNamespace()
		with patch('core.videoviewer.sys.platform', 'darwin'), \
				patch.dict(sys.modules, {'mpv': mpv}), \
				patch('core.videoviewer.ensure_libmpv_on_path') as prepare, \
				patch('core.videoviewer._open_video_view') as open_view:
			show_video_viewer(None, 'file:///a/b/c.mp4')
		prepare.assert_called_once_with()
		open_view.assert_called_once_with(None, 'file:///a/b/c.mp4', mpv, focus_view=True)

	def test_declined_libmpv_download_aborts_silently(self):
		with patch('core.videoviewer.sys.platform', 'win32'), \
				patch(
					'core.videoviewer.ensure_libmpv_on_path',
					side_effect=LibmpvDownloadDeclined(),
				), \
				patch('core.videoviewer.show_alert') as alert, \
				patch('core.videoviewer._open_video_view') as open_view:
			show_video_viewer(None, 'file:///a/b/c.mp4')
		alert.assert_not_called()
		open_view.assert_not_called()

	def test_missing_mpv_module_shows_alert(self):
		# sys.modules[name] = None makes `import name` raise ImportError. That
		# reproduces the frozen build, where the Core plugin ships as resource
		# data so PyInstaller never sees `import mpv` (see the mpv entry in
		# src/build/settings/base.json's hidden_imports).
		with patch.dict(sys.modules, {'mpv': None}), \
				patch('core.videoviewer.ensure_libmpv_on_path'), \
				patch('core.videoviewer.show_alert') as alert, \
				patch('core.videoviewer._open_video_view') as open_view:
			show_video_viewer(None, 'file:///a/b/c.mp4')
		self.assertEqual(1, alert.call_count)
		open_view.assert_not_called()
