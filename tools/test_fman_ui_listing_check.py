import unittest
from urllib.error import URLError
from unittest.mock import Mock

from listing_check import ListingSnapshot, run_listing_check
from parser import parser


class ListingCheckTest(unittest.TestCase):
	@staticmethod
	def _snapshot(path=r'C:\fixture\large', row_count=250000):
		return {'path': path, 'row_count': row_count, 'samples': []}

	@staticmethod
	def _clock():
		now = [0.0]
		def monotonic():
			return now[0]
		def sleep(seconds):
			now[0] += seconds
		return now, monotonic, sleep

	def test_parser_defaults_and_bounds(self):
		args = parser().parse_args([
			'listing-check', '--path', r'C:\fixture\large', '--count', '7',
		])
		self.assertEqual(0, args.pane)
		self.assertEqual(120000, args.wait)
		self.assertEqual(7, args.count)

	def test_poll_waits_for_matching_path_and_count(self):
		observations = iter([
			{'path': r'C:\fixture\large', 'row_count': 0, 'samples': []},
			{'path': 'file:///C:/fixture/large', 'row_count': 2,
				'samples': ['file:///C:/fixture/large/a.txt']},
		])
		now = [0.0]
		api = Mock(side_effect=lambda *_args, **_kwargs: next(observations))
		def sleep(seconds):
			now[0] += seconds
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large', expected_count=2,
			wait_ms=1000, api=api, monotonic=lambda: now[0], sleep=sleep)
		self.assertTrue(result.ready)
		self.assertEqual(2, result.row_count)
		self.assertEqual(250, result.elapsed_ms)
		self.assertEqual(2, api.call_count)

	def test_windows_file_url_matches_local_path(self):
		result = run_listing_check(
			pane=0, expected_path=r'D:\fixture\large', expected_count=1,
			wait_ms=0,
			api=Mock(return_value={
				'path': 'file://D:/fixture/large', 'row_count': 1,
				'samples': ['file://D:/fixture/large/a.txt'],
			}), monotonic=lambda: 0, sleep=Mock())
		self.assertTrue(result.ready)

	def test_posix_file_url_matches_local_path(self):
		# macOS: the pane reports a URL, the caller passes a path.
		result = run_listing_check(
			pane=0, expected_path='/Users/me/fixture/large', expected_count=1,
			wait_ms=0,
			api=Mock(return_value={
				'path': 'file:///Users/me/fixture/large', 'row_count': 1,
				'samples': ['file:///Users/me/fixture/large/a.txt'],
			}), monotonic=lambda: 0, sleep=Mock())
		self.assertTrue(result.ready)

	def test_localhost_file_url_is_a_local_path(self):
		result = run_listing_check(
			pane=0, expected_path=r'C:\x', expected_count=0, wait_ms=0,
			api=Mock(return_value={
				'path': 'file://localhost/C:/x', 'row_count': 0, 'samples': [],
			}), monotonic=lambda: 0, sleep=Mock())
		self.assertTrue(result.ready)

	def test_non_file_url_ignores_case_of_scheme_and_host_only(self):
		for expected_path, ready in (
			('MTP://phone/Folder', True), ('mtp://Phone/folder', False),
		):
			with self.subTest(expected_path=expected_path):
				result = run_listing_check(
					pane=0, expected_path=expected_path, expected_count=0,
					wait_ms=0,
					api=Mock(return_value={
						'path': 'mtp://Phone/Folder', 'row_count': 0,
						'samples': [],
					}), monotonic=lambda: 0, sleep=Mock())
				self.assertEqual(ready, result.ready)

	def test_timeout_keeps_last_observation(self):
		now = [0.0]
		api = Mock(return_value={
			'path': 'file:///C:/fixture/large', 'row_count': 0,
			'samples': [],
		})
		def sleep(seconds):
			now[0] += seconds
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large', expected_count=1,
			wait_ms=500, api=api, monotonic=lambda: now[0], sleep=sleep)
		self.assertFalse(result.ready)
		self.assertEqual(0, result.row_count)
		self.assertEqual('timed_out', result.timeout_reason)
		self.assertEqual('file:///C:/fixture/large', result.path)

	def test_timeout_then_ready_for_large_folder(self):
		now, monotonic, sleep = self._clock()
		api = Mock(side_effect=[TimeoutError('slow'),
			self._snapshot('file:///C:/fixture/large')])
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=2000, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertTrue(result.ready)
		self.assertEqual(250000, result.row_count)
		self.assertEqual(2, api.call_count)
		self.assertEqual(250, result.elapsed_ms)

	def test_url_error_with_timeout_reason_is_retried(self):
		now, monotonic, sleep = self._clock()
		api = Mock(side_effect=[URLError(TimeoutError('slow')),
			self._snapshot()])
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=1000, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertTrue(result.ready)

	def test_repeated_timeouts_without_snapshot_return_null_observation(self):
		now, monotonic, sleep = self._clock()
		api = Mock(side_effect=TimeoutError('connect timed out'))
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=500, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertFalse(result.ready)
		self.assertIsNone(result.path)
		self.assertIsNone(result.row_count)
		self.assertEqual((), result.samples)
		self.assertEqual('timed_out', result.timeout_reason)
		self.assertEqual('connect timed out', result.last_request_error)
		self.assertEqual(2, api.call_count)

	def test_last_valid_snapshot_survives_following_timeouts(self):
		now, monotonic, sleep = self._clock()
		partial = self._snapshot('file:///C:/fixture/large', 200000)
		api = Mock(side_effect=[partial, TimeoutError('slow'),
			TimeoutError('slow again'), TimeoutError('last request')])
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=750, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertFalse(result.ready)
		self.assertEqual(200000, result.row_count)
		self.assertEqual(partial['path'], result.path)
		self.assertEqual('slow again', result.last_request_error)

	def test_recovery_after_multiple_timeouts(self):
		now, monotonic, sleep = self._clock()
		api = Mock(side_effect=[TimeoutError('one'), URLError(TimeoutError('two')),
			self._snapshot()])
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=2000, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertTrue(result.ready)
		self.assertIsNone(result.last_request_error)
		self.assertEqual(3, api.call_count)

	def test_positive_wait_caps_request_timeout_and_rejects_late_success(self):
		now, monotonic, sleep = self._clock()
		def api(*_args, **kwargs):
			self.assertEqual(0.5, kwargs['timeout'])
			now[0] += 0.6
			return self._snapshot()
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=500, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertFalse(result.ready)
		self.assertEqual('timed_out', result.timeout_reason)
		self.assertEqual(250000, result.row_count)

	def test_zero_wait_makes_one_attempt_with_default_timeout(self):
		api = Mock(return_value=self._snapshot())
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=0, api=api,
			monotonic=lambda: 0, sleep=Mock())
		self.assertTrue(result.ready)
		self.assertEqual(1, api.call_count)
		self.assertEqual('/v1/listing?pane=0', api.call_args.args[2])
		self.assertEqual({'timeout': 3}, api.call_args.kwargs)
		timed_out_api = Mock(side_effect=TimeoutError('request timed out'))
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=0, api=timed_out_api,
			monotonic=lambda: 0, sleep=Mock())
		self.assertFalse(result.ready)
		self.assertEqual(1, timed_out_api.call_count)

	def test_last_request_error_is_bounded(self):
		_, monotonic, sleep = self._clock()
		api = Mock(side_effect=TimeoutError('x' * 300))
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=1, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertEqual(200, len(result.last_request_error))

	def test_wait_expiry_during_poll_sleep_starts_no_extra_request(self):
		now, monotonic, _ = self._clock()
		def sleep(seconds):
			now[0] += seconds
		api = Mock(return_value=self._snapshot(row_count=1))
		result = run_listing_check(
			pane=0, expected_path=r'C:\fixture\large',
			expected_count=250000, wait_ms=250, api=api,
			monotonic=monotonic, sleep=sleep)
		self.assertFalse(result.ready)
		self.assertEqual(1, api.call_count)

	def test_wrong_count_path_and_zero_count_readiness(self):
		for path, row_count, expected, ready in (
			(r'C:\fixture\other', 250000, 250000, False),
			(r'C:\fixture\large', 249999, 250000, False),
			(r'C:\fixture\large', 250001, 250000, False),
			(r'C:\fixture\large', 0, 0, True),
		):
			with self.subTest(path=path, row_count=row_count):
				result = run_listing_check(
					pane=0, expected_path=r'C:\fixture\large',
					expected_count=expected, wait_ms=0,
					api=Mock(return_value=self._snapshot(path, row_count)),
					monotonic=lambda: 0, sleep=Mock())
				self.assertEqual(ready, result.ready)

	def test_error_classes_other_than_timeout_are_not_retried(self):
		for error in (RuntimeError('HTTP 401'), OSError('refused'),
			URLError(OSError('connection refused'))):
			with self.subTest(error=error):
				api = Mock(side_effect=error)
				with self.assertRaises(type(error)):
					run_listing_check(
						pane=0, expected_path=r'C:\fixture\large',
						expected_count=1, wait_ms=1000, api=api,
						monotonic=lambda: 0, sleep=Mock())
				self.assertEqual(1, api.call_count)

	def test_api_failure_is_not_an_empty_listing(self):
		api = Mock(side_effect=RuntimeError('HTTP 503'))
		with self.assertRaisesRegex(RuntimeError, 'HTTP 503'):
			run_listing_check(
				pane=0, expected_path=r'C:\fixture\large', expected_count=1,
				wait_ms=1000, api=api, monotonic=lambda: 0, sleep=Mock())

	def test_parser_rejects_negative_count_and_wait_above_bound(self):
		for arguments in (
			['listing-check', '--path', 'fixture', '--count', '-1'],
			['listing-check', '--path', 'fixture', '--count', '0',
				'--wait', '600001'],
		):
			with self.subTest(arguments=arguments), \
				self.assertRaises(SystemExit):
				parser().parse_args(arguments)

	def test_malformed_snapshot_is_an_error(self):
		with self.assertRaises(ValueError):
			run_listing_check(
				pane=0, expected_path='C:/fixture/large', expected_count=1,
				wait_ms=0, api=Mock(return_value={'files': []}),
				monotonic=lambda: 0, sleep=Mock())

	def test_snapshot_rejects_more_than_five_samples(self):
		with self.assertRaises(ValueError):
			ListingSnapshot.from_response({
			'path': 'C:/fixture', 'row_count': 9,
			'samples': ['file:///x%d' % index for index in range(10)],
			})


if __name__ == '__main__':
	unittest.main()
