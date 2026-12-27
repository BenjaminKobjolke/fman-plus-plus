"""Tests for launching, parsing and owning the command-error recording session."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from launch_cleanup import StaleSweepResult
from command_error_fixture import FIXTURE_MARKER
from command_error_recording import RecordingOptions, run_owned_recording
import recording_launch


class RecordingLaunchTest(TestCase):
	def test_recording_waits_for_the_owned_app_to_finish_after_saving_evidence(self):
		session = {
			'pid': 1, 'fman_pid': 2, 'fman_start_time': 3.0,
		}
		identity = Mock(side_effect=[(2, 3.0), None])
		with patch('recording_launch.time.sleep') as sleep:
			recording_launch.wait_for_exit(session, identity)

		identity.assert_any_call(1, session)
		sleep.assert_called_once()

	def test_parser_requires_port_bounded_size_and_absolute_json_evidence(self):
		args = fman_ui._parser().parse_args([
			'record-command-error-demo', '--port', '34567',
			'--width', '1920', '--height', '1080',
			'--evidence', str(Path.cwd() / 'evidence.json'),
		])
		options = RecordingOptions.from_namespace(args)
		self.assertEqual((34567, 1920, 1080), (
			options.port, options.width, options.height))
		self.assertTrue(options.evidence.is_absolute())
		for invalid in (
			['--port', '0'],
			['--port', '65536'],
			['--width', '1279'],
			['--height', '767'],
			['--evidence', 'relative.json'],
			['--evidence', str(Path.cwd() / 'evidence.txt')],
		):
			with self.subTest(invalid=invalid), self.assertRaises(SystemExit):
				fman_ui._parser().parse_args(
					['record-command-error-demo', *invalid])

	def test_recording_launch_stages_fixed_owned_fixture_and_recorder_args(self):
		with TemporaryDirectory() as temp, \
			patch.dict(os.environ, {'TEMP': temp}), \
			patch.object(fman_ui, '_root', return_value=Path(temp) / 'fman-ui'), \
			patch.object(fman_ui, '_reserve_port', return_value=45678), \
			patch.object(fman_ui, '_wait_for_state', return_value={'ok': True}), \
			patch.object(fman_ui, 'process_start_time', return_value=10.5), \
			patch.object(fman_ui, 'fman_process_identity', return_value=(456, 20)), \
			patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
			patch.object(fman_ui, 'detached_popen') as detached, \
			patch.object(fman_ui, 'refresh_startup_metadata'), \
			patch.object(fman_ui, 'read_startup_prompts', return_value={
				'demo_mode': True, 'update_check_scheduled': False, 'dialog': None,
			}), \
			patch.object(fman_ui, '_api', return_value={
				'width': 1920, 'height': 1080,
				'available_width': 1920, 'available_height': 1080,
			}):
			detached.return_value.pid = 123
			options = RecordingOptions(34567, 1920, 1080,
				Path(temp) / 'evidence.json')
			session = fman_ui._launch_recording(options)
			command = detached.call_args.args[0]
			self.assertEqual([
				'--automation-demo', '60', '--automation-demo-port', '34567',
				'--automation-demo-width', '1920',
				'--automation-demo-height', '1080',
			], command[-8:])
			self.assertEqual(60, session['demo'])
			self.assertEqual('visual-command-error-report',
				session['command_error_recording']['demo_name'])
			self.assertEqual(str(options.evidence),
				session['command_error_recording']['evidence'])
			self.assertEqual({'width': 1920, 'height': 1080},
				session['requested_window'])
			self.assertEqual((1920, 1080), (
				session['window']['width'], session['window']['height']))
			local = Path(session['profile']) / 'Local'
			settings = json.loads((local / 'Settings.json').read_text())
			self.assertFalse(settings['error_reports'])
			self.assertFalse(settings['usage_metrics'])
			fixture = session['command_error_fixture']
			self.assertEqual(session['session_id'], fixture['session_id'])
			self.assertEqual(
				str(Path(session['profile']).resolve()), fixture['profile'])
			self.assertEqual(str(Path(session['profile']).resolve()),
				detached.call_args.kwargs['env'][FIXTURE_MARKER])
			self.assertEqual(1, detached.call_count)  # only child app; no reaper
			self.assertFalse(any('session_reaper.py' in str(call.args[0])
				for call in detached.call_args_list))

	def test_startup_failure_cleans_only_the_owned_recording_session(self):
		with TemporaryDirectory() as temp:
			unrelated = Path(temp) / 'unrelated-profile'
			unrelated.mkdir()
			sentinel = unrelated / 'keep.txt'
			sentinel.write_text('keep', encoding='utf-8')
			with patch.dict(os.environ, {'TEMP': temp}), \
				patch.object(fman_ui, '_root', return_value=Path(temp) / 'fman-ui'), \
				patch.object(fman_ui, '_reserve_port', return_value=45678), \
				patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
				patch.object(fman_ui, '_start_fman', side_effect=RuntimeError(
					'startup failed')):
				with self.assertRaisesRegex(RuntimeError, 'startup failed'):
					fman_ui._launch_recording(RecordingOptions(
						34567, 1920, 1080, Path(temp) / 'evidence.json'))
			self.assertEqual([], list((Path(temp) / 'fman-ui').glob('*/')))
			self.assertEqual('keep', sentinel.read_text(encoding='utf-8'))

	def test_ordinary_fixture_launch_still_rejects_demo_and_first_start(self):
		for argv in (
			['launch', '--command-error-fixture', '--demo', '60'],
			['launch', '--command-error-fixture', '--first-start'],
		):
			args = fman_ui._parser().parse_args(argv)
			with self.subTest(argv=argv), self.assertRaises(ValueError):
				from launch_setup import validate_launch_args
				validate_launch_args(args)

	def test_owned_recording_always_closes_its_session(self):
		options = RecordingOptions(34567, 1920, 1080, Path.cwd() / 'evidence.json')
		session = object()
		closed = []
		self.assertEqual('recorded', run_owned_recording(
			options, lambda _: session, lambda owned, _: (
				self.assertIs(session, owned), 'recorded')[1], closed.append))
		self.assertEqual([session], closed)
		closed.clear()
		with self.assertRaisesRegex(RuntimeError, 'recording failed'):
			run_owned_recording(
				options, lambda _: session,
				lambda *_: (_ for _ in ()).throw(RuntimeError('recording failed')),
				closed.append)
		self.assertEqual([session], closed)

	def test_timeout_makes_driver_fail_and_still_closes_the_recording_session(self):
		session = {'session_id': 'owned-session'}
		with patch.object(fman_ui, '_launch_recording', return_value=session), \
				patch.object(recording_launch, 'record_command_error_demo',
					side_effect=TimeoutError('recording timed out')), \
				patch.object(fman_ui, '_close_recording_session') as close:
			result = fman_ui.main([
				'record-command-error-demo', '--port', '34567',
				'--width', '1920', '--height', '1080',
				'--evidence', str(Path.cwd() / 'evidence.json'),
			])
		self.assertEqual(1, result)
		close.assert_called_once_with(session)
