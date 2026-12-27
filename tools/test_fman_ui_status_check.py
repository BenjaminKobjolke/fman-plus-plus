"""Deterministic tests for timed status visibility observations."""

from io import StringIO
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

from dispatch import dispatch
from parser import parser
from status_check import run_status_check


def _snapshot(message_id=1, text='Copied 2 files', shown=1000, sampled=1000,
		active=True, visible=True):
	return {
		'message_id': message_id, 'message_text': text,
		'shown_at_ms': shown, 'sampled_at_ms': sampled,
		'current_text': text if active else 'Ready',
		'active': active, 'visible': visible,
	}


class StatusCheckTest(TestCase):
	def test_held_sync_result_check_requires_valid_options(self) -> None:
		command = parser()
		baseline = [
			'sync-result-check', '--session', '1' * 32, '--hold-id', '3' * 32,
			'--target', 'settings', '--expect', 'status',
			'--contains', 'Settings are up to date',
		]
		self.assertEqual(5000, command.parse_args(baseline).wait)
		for invalid in (
			['--session', '../profile'], ['--hold-id', 'wrong'],
			['--contains', ' '], ['--target', 'other'], ['--expect', 'other'],
			['--wait', '-1'], ['--wait', '60001'],
		):
			with self.subTest(invalid=invalid), self.assertRaises(SystemExit), \
				patch('sys.stderr', new=StringIO()):
				command.parse_args([*baseline, *invalid])

	def test_status_is_registered_as_a_read_only_session_command(self):
		args = parser().parse_args(['status', '--session', 'fixture'])
		api = Mock(return_value=_snapshot())
		with patch('dispatch.guard_input') as guard:
			result = dispatch(args, {'session_id': 'fixture'}, api, Mock())
		self.assertEqual(_snapshot(), result)
		api.assert_called_once_with({'session_id': 'fixture'}, 'GET', '/v1/status')
		guard.assert_not_called()

	def test_parser_defaults_and_full_parser_to_dispatch_observation(self):
		args = parser().parse_args([
			'status-check', '--contains', 'Copied ', '--session', 'fixture'])
		self.assertEqual([1000, 4000, 7500, 9000], args.at)
		self.assertEqual(5000, args.wait)
		self.assertIsNone(args.after_id)
		clock = _Clock()
		api = _StatusApi(clock)
		with patch('status_check.time.monotonic', clock.monotonic), \
			patch('status_check.time.sleep', clock.sleep), \
			patch('dispatch.guard_input') as guard:
			result = dispatch(args, {'session_id': 'fixture'}, api, Mock())
		self.assertEqual(1, result['message_id'])
		self.assertEqual([1000, 4000, 7500, 9000], [
			item['requested_ms'] for item in result['checkpoints']])
		self.assertEqual([1000, 4000, 7500, 9000], [
			item['elapsed_ms'] for item in result['checkpoints']])
		self.assertTrue(all(item['visible'] for item in result['checkpoints']))
		self.assertTrue(all(call[1:3] == ('GET', '/v1/status')
			for call in api.calls))
		guard.assert_not_called()

	def test_acquires_matching_message_that_is_already_active(self):
		result = _run(['status-check', '--contains', 'Copied', '--at', '0'], [
			_snapshot(sampled=1200)])
		self.assertTrue(result['found'])
		self.assertEqual(1, result['message_id'])
		self.assertEqual(1200, result['checkpoints'][0]['snapshot']['sampled_at_ms'])

	def test_waits_until_a_new_matching_message_appears(self):
		snapshots = [
			_snapshot(message_id=3, text='Older Copied', sampled=1000, active=False),
			_snapshot(message_id=4, sampled=1000),
		]
		result, clock = _run_with_clock(
			['status-check', '--contains', 'Copied', '--after-id', '3',
				'--at', '0', '--wait', '200'], snapshots)
		self.assertEqual(4, result['message_id'])
		self.assertEqual([.1], clock.sleeps)

	def test_active_message_at_or_below_baseline_is_not_acquired(self):
		result, clock = _run_with_clock(
			['status-check', '--contains', 'Copied', '--after-id', '4',
				'--at', '0', '--wait', '100'], [
				_snapshot(message_id=4, sampled=1000),
				_snapshot(message_id=5, sampled=1000),
			])
		self.assertEqual(5, result['message_id'])
		self.assertEqual([.1], clock.sleeps)

	def test_expired_identical_message_cannot_be_acquired(self):
		result = _run([
			'status-check', '--contains', 'Copied', '--after-id', '4',
			'--at', '0', '--wait', '0',
		], [_snapshot(message_id=5, sampled=6001, active=False, visible=False)])
		self.assertFalse(result['found'])
		self.assertEqual([], result['checkpoints'])

	def test_no_match_timeout_including_zero_wait_returns_no_checkpoints(self):
		for wait in ('0', '200'):
			with self.subTest(wait=wait):
				result, clock = _run_with_clock([
					'status-check', '--contains', 'Copied', '--at', '0',
					'--wait', wait], [
					_snapshot(text='Other', sampled=1000),
					_snapshot(text='Other', sampled=1000),
					_snapshot(text='Other', sampled=1000),
				])
				self.assertFalse(result['found'])
				self.assertEqual([], result['checkpoints'])
				self.assertEqual('timed_out', result['reason'])

	def test_uses_snapshot_time_and_marks_late_checkpoints_missed(self):
		result = _run(['status-check', '--contains', 'Copied', '--at', '0', '1000'], [
			_snapshot(sampled=1300), _snapshot(sampled=2301),
		])
		first, second = result['checkpoints']
		self.assertTrue(first['missed'])
		self.assertIsNone(first['visible'])
		self.assertEqual(300, first['late_by_ms'])
		self.assertTrue(second['missed'])
		self.assertEqual(1301, second['elapsed_ms'])

	def test_acquisition_sample_within_allowance_serves_the_checkpoint(self):
		for sampled in (2000, 2100, 2250):
			with self.subTest(sampled=sampled):
				result, clock = _run_with_clock(
					['status-check', '--contains', 'Copied', '--at', '1000'], [
						_snapshot(sampled=sampled), _snapshot(sampled=2400),
					])
				checkpoint, = result['checkpoints']
				self.assertFalse(checkpoint['missed'])
				self.assertTrue(checkpoint['visible'])
				self.assertEqual(sampled - 1000, checkpoint['elapsed_ms'])
				self.assertEqual([], clock.sleeps)

	def test_checkpoint_targets_do_not_accumulate_api_latency(self):
		clock = _Clock()
		reads = 0
		def api(*_args, **_kwargs):
			nonlocal reads
			reads += 1
			if reads > 1:
				clock.value += .04
			return _snapshot(sampled=1000 + round(clock.value * 1000))
		args = parser().parse_args([
			'status-check', '--contains', 'Copied', '--at', '100', '200'])
		with patch('status_check.time.monotonic', clock.monotonic), \
			patch('status_check.time.sleep', clock.sleep):
			result = run_status_check(args, {}, api).to_dict()
		self.assertEqual([100, 200], [
			item['requested_ms'] for item in result['checkpoints']])
		self.assertEqual([140, 240], [
			item['elapsed_ms'] for item in result['checkpoints']])
		self.assertEqual([.1, .06], clock.sleeps)

	def test_reports_expiry_hidden_replacement_and_identical_replacement(self):
		cases = [
			(_snapshot(active=False, visible=False), False),
			(_snapshot(visible=False), False),
			(_snapshot(message_id=2), False),
			(_snapshot(message_id=2, text='Copied 2 files'), False),
		]
		for sample, expected in cases:
			with self.subTest(sample=sample):
				result = _run([
					'status-check', '--contains', 'Copied', '--at', '0', '1000'], [
					_snapshot(sampled=1000), sample,
				])
			self.assertEqual(expected, result['checkpoints'][1]['visible'])

	def test_eight_second_boundary_and_replacement_do_not_restart_target(self):
		result, clock = _run_with_clock(
			['status-check', '--contains', 'Copied', '--at', '7500', '9000'], [
				_snapshot(sampled=1000),
				_snapshot(sampled=8500),
				_snapshot(sampled=10000, active=False, visible=False),
			])
		self.assertEqual(1, result['message_id'])
		self.assertEqual([True, False], [
			item['visible'] for item in result['checkpoints']])
		self.assertEqual([7500, 9000], [
			item['elapsed_ms'] for item in result['checkpoints']])
		self.assertEqual([7.5, 1.5], clock.sleeps)

	def test_replacement_does_not_restart_acquisition_for_later_checkpoints(self):
		result, _ = _run_with_clock(
			['status-check', '--contains', 'Copied', '--at', '0', '1000', '2000'], [
				_snapshot(sampled=1000),
				_snapshot(message_id=2, sampled=2000),
				_snapshot(message_id=3, sampled=3000),
			])
		self.assertEqual([True, False, False], [
			item['visible'] for item in result['checkpoints']])
		self.assertEqual(1, result['message_id'])

	def test_malformed_snapshot_and_transport_failure_are_errors(self):
		with self.assertRaisesRegex(RuntimeError, 'malformed'):
			_run(['status-check', '--contains', 'Copied', '--at', '0'], [{}])
		with self.assertRaisesRegex(RuntimeError, 'connection failed'):
			_run(['status-check', '--contains', 'Copied', '--at', '0'], [
				RuntimeError('connection failed')])
		with self.assertRaisesRegex(RuntimeError, '404'):
			_run(['status-check', '--contains', 'Copied', '--at', '0'], [
				RuntimeError('404 unsupported endpoint')])

	def test_parser_rejects_empty_selector_invalid_ids_and_bad_schedules(self):
		for argv in (
			['status-check', '--contains', ' ', '--session', 's'],
			['status-check', '--contains', 'x', '--after-id', '-1'],
			['status-check', '--contains', 'x', '--at', '2', '1'],
			['status-check', '--contains', 'x', '--at', '1', '1'],
			['status-check', '--contains', 'x', '--at', '60001'],
			['status-check', '--contains', 'x', '--at'] + [
				str(value) for value in range(33)],
			['status-check', '--contains', 'x', '--wait', '60001'],
		):
			with self.subTest(argv=argv), self.assertRaises(SystemExit):
				parser().parse_args(argv)


class _Clock:
	def __init__(self):
		self.value = 0.0
		self.sleeps = []

	def monotonic(self):
		return self.value

	def sleep(self, seconds):
		self.sleeps.append(seconds)
		self.value += seconds


class _StatusApi:
	def __init__(self, clock):
		self.clock = clock
		self.calls = []

	def __call__(self, session, method, path, payload=None):
		self.calls.append((session, method, path, payload))
		return _snapshot(sampled=1000 + round(self.clock.value * 1000))


def _run(argv, replies):
	return _run_with_clock(argv, replies)[0]


def _run_with_clock(argv, replies):
	args = parser().parse_args(argv + ['--session', 'fixture'])
	clock = _Clock()
	replies = iter(replies)
	def reply(*_args, **_kwargs):
		result = next(replies)
		if isinstance(result, BaseException):
			raise result
		return result
	api = Mock(side_effect=reply)
	with patch('status_check.time.monotonic', clock.monotonic), \
		patch('status_check.time.sleep', clock.sleep):
		return run_status_check(args, {}, api).to_dict(), clock
