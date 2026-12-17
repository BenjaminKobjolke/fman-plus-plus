import unittest
from unittest.mock import Mock

from listing_check import ListingSnapshot, run_listing_check
from parser import parser


class ListingCheckTest(unittest.TestCase):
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
		api = Mock(side_effect=lambda *_args: next(observations))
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
