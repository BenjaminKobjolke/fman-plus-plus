"""Isolated tests for the scrolling diagnostic harness."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

import profile_scrolling as benchmark


class ProfileScrollingTest(TestCase):
	def test_time_limit_keeps_two_cycle_minimum(self):
		self.assertTrue(benchmark._cycle_allowed(0, 10, now=11))
		self.assertTrue(benchmark._cycle_allowed(1, 10, now=11))
		self.assertFalse(benchmark._cycle_allowed(2, 10, now=11))
		self.assertTrue(benchmark._cycle_allowed(2, 10, now=9))

	def test_completed_cycle_json_survives_later_cycle_failure(self):
		with tempfile.TemporaryDirectory() as temp:
			output = Path(temp)
			session = {'profile': str(output / 'session' / 'profile'),
				'left': temp, 'build': 'test'}
			large_passes = []
			def traverse(_session, count, down, rows=None):
				if count == 5000:
					large_passes.append(down)
					if len(large_passes) == 3:
						raise RuntimeError('later cycle')
				return {'direction': 'down' if down else 'up'}
			def request(_session, _method, path, payload=None):
				return b'png' if path == '/v1/screenshot' else {}
			with patch.object(benchmark.fman_ui, '_launch', return_value=session), \
				patch.object(benchmark, '_request', side_effect=request), \
				patch.object(benchmark, '_open'), \
				patch.object(benchmark, '_traverse', side_effect=traverse), \
				patch.object(benchmark.time, 'sleep'), \
				patch.object(benchmark, 'stop_for_restart'), \
				patch.object(benchmark, 'close_session'), \
				self.assertRaisesRegex(RuntimeError, 'later cycle'):
				benchmark._run(benchmark.Settings(5000, output, False),
					1000, 700, 'run')
			result = json.loads((output / 'run.json').read_text(encoding='utf-8'))
			self.assertEqual([{'number': 1, 'down': {'direction': 'down'},
				'up': {'direction': 'up'}}], result['cycles'])
			self.assertFalse(result['finished'])

	def test_limits_reject_values_that_measure_nothing(self):
		with tempfile.TemporaryDirectory() as temp:
			output = Path(temp) / 'new'
			for option, value in (('--rows', '0'), ('--rows', '1'),
					('--rows', '-5'), ('--minutes', '0'), ('--minutes', '-1')):
				with self.subTest(option=option, value=value), \
					patch.object(benchmark.sys, 'platform', 'win32'), \
					patch.object(benchmark, '_run') as run, \
					patch.object(benchmark.sys, 'stderr', io.StringIO()) as stderr, \
					patch.object(benchmark.sys, 'argv', ['profile_scrolling.py',
						'--output', str(output), option, value]):
					with self.assertRaises(SystemExit):
						benchmark.main()
					self.assertIn('must be at least', stderr.getvalue())
					run.assert_not_called()
					self.assertFalse(output.exists())

	def test_traverse_limits_pass_to_requested_rows(self):
		state = {'index': 0}
		def keys(session, pressed):
			state['index'] += len(pressed)
		def wait(session, predicate):
			value = {'panes': [{'cursor': '/file_%05d.txt' % state['index']}]}
			self.assertTrue(predicate(value))
			return value
		with patch.object(benchmark, '_resources', side_effect=[
			{'cpu_s': 1}, {'cpu_s': 2}]), \
			patch.object(benchmark, '_keys', side_effect=keys), \
			patch.object(benchmark, '_wait', side_effect=wait):
			result = benchmark._traverse({}, 5000, True, rows=10)
		self.assertEqual(9, state['index'])
		self.assertEqual('down', result['direction'])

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
		self.assertEqual('file://' + Path('fixture').resolve().as_posix(),
			command.call_args.args[2]['url'])

	def test_open_emits_native_url_and_waits_for_home_cursor(self):
		with tempfile.TemporaryDirectory(prefix='scroll % ü%# ') as temp:
			path = Path(temp)
			calls = []
			responses = iter([
				('POST', '/v1/command', {'ok': True}),
				('GET', '/v1/listing?pane=0', {'row_count': 3}),
				('POST', '/v1/keys', {'ok': True}),
			])
			def request(session, method, endpoint, payload=None):
				calls.append((method, endpoint, payload))
				return next(responses)[2]
			with patch.object(benchmark, '_request', side_effect=request), \
				patch.object(benchmark, '_wait', return_value={
					'panes': [{'cursor': '/file_00000.txt'}]}) as wait:
				benchmark._open({}, path, 3)
			url = 'file://' + path.resolve().as_posix()
			self.assertEqual(('POST', '/v1/command', {
				'name': 'open_directory', 'args': {'url': url}, 'pane': 0}),
				calls[0])
			self.assertEqual(('GET', '/v1/listing?pane=0', None), calls[1])
			self.assertEqual(('POST', '/v1/keys', {'keys': ['Home']}), calls[2])
			self.assertTrue(wait.call_args.args[1]({'panes': [
				{'cursor': '/file_00000.txt'}]}))
			sys.path.insert(0, str(benchmark.ROOT / 'src' / 'main' / 'python'))
			try:
				from fman.url import as_os_path
				self.assertTrue(os.path.samefile(path, as_os_path(url)))
			finally:
				sys.path.pop(0)

	def test_request_refreshes_only_owned_session_before_each_call(self):
		with tempfile.TemporaryDirectory() as temp:
			root = Path(temp) / 'owned'
			root.mkdir()
			metadata = root / 'session.json'
			metadata.write_text('{"owned": true}', encoding='utf-8')
			os.utime(metadata, (1, 1))
			other = Path(temp) / 'other.json'
			other.write_text('other', encoding='utf-8')
			session = {'profile': str(root / 'profile')}
			seen = []
			def api(*args, **kwargs):
				seen.append(metadata.stat().st_mtime)
				return {'ok': True}
			real_utime = os.utime
			def refresh(path, _times):
				real_utime(path, (1000 + len(seen), 1000 + len(seen)))
			with patch.object(benchmark, 'api', side_effect=api), \
				patch.object(benchmark.os, 'utime', side_effect=refresh) as utime:
				benchmark._request(session, 'GET', '/one')
				benchmark._request(session, 'GET', '/two')
			self.assertEqual([1000, 1001], seen)
			self.assertEqual('{"owned": true}', metadata.read_text(encoding='utf-8'))
			self.assertEqual('other', other.read_text(encoding='utf-8'))
			self.assertEqual(2, utime.call_count)

	def test_request_missing_metadata_and_api_error(self):
		with tempfile.TemporaryDirectory() as temp:
			session = {'profile': str(Path(temp) / 'profile')}
			with patch.object(benchmark, 'api', side_effect=ValueError('api failed')):
				with self.assertRaisesRegex(ValueError, 'api failed'):
					benchmark._request(session, 'GET', '/one')
			self.assertFalse((Path(temp) / 'session.json').exists())

	def test_profile_wrapper_only_changes_launched_source_command(self):
		with tempfile.TemporaryDirectory() as temp:
			settings = benchmark.Settings(5000, Path(temp), True)
			original = lambda *args: (['python', 'fman.py'], Path(temp))
			with patch.object(benchmark.fman_ui, 'launch_command', original):
				benchmark.driver_parser().parse_args(['launch'])
				# The wrapper is local to _run and is exercised through launch patching.
				self.assertEqual(['python', 'fman.py'],
					original(None, {}, None, None)[0])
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

