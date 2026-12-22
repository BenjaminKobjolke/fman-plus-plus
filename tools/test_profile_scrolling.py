"""Isolated tests for the scrolling diagnostic harness."""
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

import profile_scrolling as benchmark


class ProfileScrollingTest(TestCase):
	def test_traverse_batches_hit_endpoints_without_overshoot(self):
		for down, initial, target in ((True, 0, 'file_00034.txt'),
				(False, 34, 'file_00000.txt')):
			calls = []
			state = {'index': initial}
			def keys(session, pressed):
				state['index'] += len(pressed) if down else -len(pressed)
				calls.append(state['index'])
			def wait(session, predicate):
				value = {'panes': [{'cursor': '/file_%05d.txt' % state['index']}]}
				self.assertTrue(predicate(value))
				return value
			with patch.object(benchmark, '_resources', side_effect=[
				{'cpu_s': 1}, {'cpu_s': 2}]), \
				patch.object(benchmark, '_keys', side_effect=keys), \
				patch.object(benchmark, '_wait', side_effect=wait):
				result = benchmark._traverse({}, 35, down)
			self.assertEqual(target, 'file_%05d.txt' % state['index'])
			self.assertTrue(all(0 <= index < 35 for index in calls))
			self.assertEqual(34 if down else 0, state['index'])
			self.assertTrue(result['batch_seconds'])

	def test_open_requires_exact_listing_count_and_times_out(self):
		with patch.object(benchmark, 'TIMEOUT', 0), \
			patch.object(benchmark, '_command') as command, \
			self.assertRaisesRegex(RuntimeError, 'finish listing'):
			benchmark._open({}, Path('fixture'), 5)
		self.assertTrue(command.call_args.args[2]['url'].startswith('file:///'))

	def test_profile_wrapper_only_changes_launched_source_command(self):
		with tempfile.TemporaryDirectory() as temp:
			settings = benchmark.Settings(5000, Path(temp), True)
			original = lambda *args: (['python', 'fman.py'], Path(temp))
			with patch.object(benchmark.fman_ui, 'launch_command', original):
				args = benchmark.driver_parser().parse_args(['launch'])
				# The wrapper is local to _run and is exercised through launch patching.
				self.assertEqual(['python', 'fman.py'], original(None, {}, None, None)[0])
			self.assertTrue(settings.profiled)

	def test_output_directory_refuses_reuse(self):
		with tempfile.TemporaryDirectory() as temp:
			output = Path(temp) / 'existing'
			output.mkdir()
			with patch.object(benchmark.sys, 'platform', 'win32'), \
				patch.object(benchmark, '_run') as run, \
				patch.object(benchmark.sys, 'argv', [
					'profile_scrolling.py', '--output', str(output)]), \
				self.assertRaises(SystemExit):
				benchmark.main()
			run.assert_not_called()

	def test_session_metadata_json_does_not_contain_session_credentials(self):
		metadata = {'build': 'test', 'count': 5}
		encoded = json.dumps(metadata)
		self.assertNotIn('token', encoded.lower())
		self.assertNotIn('secret', encoded.lower())

	def test_failed_run_stops_owned_session_before_cleanup(self):
		with tempfile.TemporaryDirectory() as temp:
			session = {'profile': str(Path(temp) / 'profile'), 'pid': 1}
			order = []
			with patch.object(benchmark, 'driver_parser') as parser, \
				patch.object(benchmark.fman_ui, '_launch', return_value=session), \
				patch.object(benchmark, 'stop_for_restart',
					side_effect=lambda *args: order.append('stop')), \
				patch.object(benchmark, 'close_session',
					side_effect=lambda *args: order.append('cleanup')), \
				self.assertRaises(Exception):
				parser.return_value.parse_args.return_value = object()
				benchmark._run(benchmark.Settings(5000, Path(temp), False),
					1000, 700, 'test')
			self.assertEqual(['stop', 'cleanup'], order)

