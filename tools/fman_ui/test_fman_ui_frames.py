"""Tests for screen-frame capture and burst orchestration."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from dispatch import dispatch
from frame_burst import BurstResult, FrameStats, run_frames
from frame_capture import CapturedFrame, brightness_stats, write_png
from parser import parser
from window_size import png_size


class FrameCaptureTest(TestCase):
	def test_brightness_stats_measure_mean_and_spread(self):
		self.assertEqual((255, 0), brightness_stats(bytes([255, 255, 255, 0]), 1, 1))
		self.assertEqual((0, 0), brightness_stats(bytes([0, 0, 0, 0]), 1, 1))
		mean, spread = brightness_stats(
			bytes([255, 255, 255, 0, 0, 0, 0, 0]), 2, 1)
		self.assertEqual(127.5, mean)
		self.assertGreater(spread, 100)

	def test_png_writer_emits_a_valid_image(self):
		with self.subTest('dimensions'):
			data = write_png(2, 1, bytes([0, 0, 0, 255, 255, 255, 255, 255]))
			self.assertEqual(b'\x89PNG\r\n\x1a\n', data[:8])
			self.assertEqual((2, 1), png_size(data))

	@patch('frame_capture.os.name', 'posix')
	def test_capture_refuses_non_windows(self):
		from frame_capture import require_windows
		with self.assertRaisesRegex(RuntimeError, 'Windows'):
			require_windows()


class FrameBurstTest(TestCase):
	def test_delta_and_summary_name_brightest_frame_and_largest_change(self):
		frames = [
			FrameStats(0, 10, 0, None, None),
			FrameStats(1, 240, 2, 230, None),
			FrameStats(2, 30, 4, 210, None),
		]
		result = BurstResult.from_frames(frames, 2, False)
		self.assertEqual([None, 230, 210], [frame.delta for frame in result.frames])
		self.assertEqual(1, result.summary.brightest_frame)
		self.assertEqual(1, result.summary.largest_change_frame)

	def test_burst_stops_at_duration_and_max_frames(self):
		duration_result = _run_with_fake_capture(
			_args(keys=['A'], duration=20, interval=1, max_frames=50))
		self.assertGreater(duration_result['summary']['frame_count'], 1)
		self.assertLess(duration_result['summary']['frame_count'], 50)
		max_result = _run_with_fake_capture(
			_args(keys=['A'], duration=1000, interval=0, max_frames=3))
		self.assertEqual(3, max_result['summary']['frame_count'])
		self.assertGreater(max_result['summary']['fps'], 0)

	def test_keys_are_posted_once_while_capture_is_running(self):
		args = _args(keys=['Backspace', 'Enter'], duration=40, interval=1)
		calls = []
		api = Mock(side_effect=lambda _session, method, path, payload=None: (
			calls.append(('api', method, path, payload)) or {'title': 'fman'}))
		with patch('frame_burst.frame_capture.prepare_capture',
				return_value=_FakeCapture(calls)), \
			patch('frame_burst.time.sleep', side_effect=lambda _seconds: None):
			result = run_frames(args, {}, api)
		self.assertEqual([['Backspace', 'Enter']], [
			entry[3]['keys'] for entry in calls
			if entry[0] == 'api' and entry[2] == '/v1/keys'])
		self.assertLess(calls.index(('grab',)), next(
			index for index, entry in enumerate(calls)
			if entry[0] == 'api' and entry[2] == '/v1/keys'))
		self.assertGreaterEqual(result['summary']['frame_count'], 1)

	def test_restore_minimizes_waits_and_posts_restore_message(self):
		args = _args(restore=True, minimized_wait=2, duration=50)
		calls = []
		api = Mock(side_effect=lambda _session, method, path, payload=None: (
			calls.append(('api', method, path, payload)) or {'title': 'fman'}))
		with patch('frame_burst.frame_capture.prepare_capture',
				return_value=_FakeCapture(calls)), \
			patch('frame_burst.frame_capture.restore_window') as restore, \
			patch('frame_burst.time.sleep') as sleep:
			run_frames(args, {}, api)
		self.assertIn(('api', 'POST', '/v1/command', {
			'name': 'minimize', 'args': {}, 'pane': 0,
		}), calls)
		sleep.assert_any_call(.002)
		restore.assert_called_once_with(42)

	def test_topmost_is_removed_when_the_step_raises(self):
		args = _args(keys=['A'], duration=50)
		calls = []
		api = Mock(side_effect=RuntimeError('step failed'))
		capture = _FakeCapture(calls)
		with patch('frame_burst.frame_capture.prepare_capture',
				return_value=capture):
			with self.assertRaisesRegex(RuntimeError, 'step failed'):
				run_frames(args, {}, api)
		self.assertEqual([True, False], capture.topmost)

	def test_save_dir_writes_one_png_per_frame(self):
		args = _args(keys=['A'], duration=20, save_dir='frames')
		with patch('frame_burst.frame_capture.prepare_capture',
				return_value=_FakeCapture([])), \
			patch('frame_burst.time.sleep', side_effect=lambda _seconds: None), \
			patch('frame_burst.Path.mkdir'), \
			patch('frame_burst.Path.write_bytes') as write:
			result = run_frames(args, {}, Mock())
		self.assertEqual(result['summary']['frame_count'], write.call_count)
		for data in (call.args[0] for call in write.call_args_list):
			self.assertEqual((1, 1), png_size(data))

	def test_parser_requires_one_step_mode(self):
		with self.assertRaises(SystemExit):
			parser().parse_args(['frames'])
		with self.assertRaises(SystemExit):
			parser().parse_args(['frames', '--keys', 'A', '--restore'])
		self.assertEqual(['A', 'B'], parser().parse_args(
			['frames', '--keys', 'A', 'B']).keys)

	def test_parser_rejects_frame_limits_that_cannot_capture(self):
		for option, value in (('--duration', '0'), ('--max-frames', '0'),
				('--interval', '-1'), ('--minimized-wait', '-1')):
			with self.subTest(option), self.assertRaises(SystemExit):
				parser().parse_args(['frames', '--keys', 'A', option, value])
		self.assertEqual(0, parser().parse_args(
			['frames', '--restore', '--interval', '0']).interval)

	def test_dispatch_handles_frames(self):
		args = _args(keys=['A'], duration=1)
		with patch('dispatch.guard_input', return_value={}), \
			patch('dispatch.run_frames', return_value={'ok': True}) as handler:
			self.assertEqual({'ok': True}, dispatch(
				args, {}, Mock(), lambda _milliseconds: None))
		self.assertTrue(handler.called)


def _args(**values):
	defaults = dict(
		action='frames', keys=None, restore=False, duration=30, interval=0,
		max_frames=4, save_dir=None, minimized_wait=1,
	)
	defaults.update(values)
	return SimpleNamespace(**defaults)


def _run_with_fake_capture(args):
	with patch('frame_burst.frame_capture.prepare_capture',
			return_value=_FakeCapture([])):
		return run_frames(args, {}, Mock())


class _FakeCapture:
	def __init__(self, calls):
		self.calls = calls
		self.topmost = []

	def set_topmost(self, enabled):
		self.topmost.append(enabled)

	def grab(self):
		self.calls.append(('grab',))
		return CapturedFrame(1, 1, bytes([100, 100, 100, 255]))

	def covered(self):
		return False

	@property
	def hwnd(self):
		return 42
