import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import command_error_fixture
from command_error_fixture import (
	FIXTURE_COMMAND, FIXTURE_MARKER, METADATA_NAME, RECEIPTS_NAME,
	CommandErrorFixtureMetadata, command_error_reports, prepare_fixture,
	read_receipts,
)
import fman_ui
from launch_cleanup import StaleSweepResult
from fixture_wait_stub import SkipFixtureWait
from launch_setup import fman_environment, validate_launch_args
from parser import parser
import session_reaper
from test_fman_ui_cleanup_stages import without_real_recycle_bin


class CommandErrorFixtureDriverTest(SkipFixtureWait, TestCase):
	def test_parser_exposes_opt_in_and_receipt_readout(self):
		launch = parser().parse_args(['launch', '--command-error-fixture'])
		readout = parser().parse_args([
			'command-error-reports', '--session', 'session-1'])
		self.assertTrue(launch.command_error_fixture)
		self.assertEqual(('command-error-reports', 'session-1'),
			(readout.action, readout.session))

	def test_fixture_refuses_first_start_and_demo_modes(self):
		for args in (['launch', '--first-start', '--command-error-fixture'],
				['launch', '--demo', '1', '--command-error-fixture']):
			with self.assertRaises(ValueError):
				validate_launch_args(parser().parse_args(args))

	def test_inherited_marker_is_removed_and_opt_in_marker_is_profile_scoped(self):
		with tempfile.TemporaryDirectory() as temp:
			profile = Path(temp) / 'profile'
			ordinary = {'profile': str(profile)}
			fixture = {'profile': str(profile), 'command_error_fixture': {
				'session_id': 'session-1', 'profile': str(profile),
				'command': FIXTURE_COMMAND,
			}}
			with patch.dict(os.environ, {FIXTURE_MARKER: 'stale'}):
				self.assertNotIn(FIXTURE_MARKER, fman_environment(ordinary))
				environment = fman_environment(fixture)
			self.assertEqual(str(profile.resolve()), environment[FIXTURE_MARKER])
			self.assertIn('127.0.0.1', environment['NO_PROXY'])
			self.assertIn('127.0.0.1', environment['no_proxy'])

	def test_staged_fixtures_are_owned_by_independent_profiles(self):
		root = Path(__file__).resolve().parents[1]
		with tempfile.TemporaryDirectory() as temp:
			first = Path(temp) / 'fman-ui' / 'session-1' / 'profile'
			second = Path(temp) / 'fman-ui' / 'session-2' / 'profile'
			first_meta = prepare_fixture(first, root, 'session-1')
			second_meta = prepare_fixture(second, root, 'session-2')
			self.assertNotEqual(first_meta.profile, second_meta.profile)
			self.assertEqual(first_meta.session_id, 'session-1')
			self.assertEqual(second_meta.session_id, 'session-2')
			self.assertTrue(
				(first / 'Local' / 'CommandErrorFixtureConfig.json').is_file())
			self.assertTrue(
				(second / 'Local' / 'CommandErrorFixtureConfig.json').is_file())
			self._write_receipt_snapshot(first, 'session-1', 'start-1', {
				'kind': 'manual', 'message': 'first session',
			})
			self._write_receipt_snapshot(second, 'session-2', 'start-2', {
				'kind': 'manual', 'message': 'second session',
			}, 'http://127.0.0.1:1235')
			with patch.dict(os.environ, {'TEMP': temp}):
				first_receipts = read_receipts(
					first, 'session-1', 'start-1', 'http://127.0.0.1:1234')
				second_receipts = read_receipts(
					second, 'session-2', 'start-2', 'http://127.0.0.1:1235')
			self.assertEqual('first session', first_receipts[0].report['message'])
			self.assertEqual('second session', second_receipts[0].report['message'])

	def test_receipt_readout_distinguishes_empty_from_stale_or_malformed_data(self):
		with tempfile.TemporaryDirectory() as temp:
			profile = Path(temp) / 'fman-ui' / 'session-1' / 'profile'
			self._write_receipt_snapshot(profile, 'session-1', 'start-1', None)
			receipts_path = profile / 'Local' / RECEIPTS_NAME
			with patch.dict(os.environ, {'TEMP': temp}):
				self.assertEqual((), read_receipts(
					profile, 'session-1', 'start-1', 'http://127.0.0.1:1234'))
				receipts_path.write_text(json.dumps({
					'session_id': 'session-1', 'start_id': 'old-start', 'receipts': [],
				}), encoding='utf-8')
				with self.assertRaisesRegex(RuntimeError, 'stale or invalid'):
					read_receipts(profile, 'session-1', 'start-1',
						'http://127.0.0.1:1234')
				receipts_path.write_text('{ malformed', encoding='utf-8')
				with self.assertRaisesRegex(RuntimeError, 'missing or malformed'):
					read_receipts(profile, 'session-1', 'start-1',
						'http://127.0.0.1:1234')

	def _write_receipt_snapshot(self, profile, session_id, start_id, report,
			endpoint='http://127.0.0.1:1234'):
		profile = Path(profile).resolve()
		local = profile / 'Local'
		local.mkdir(parents=True, exist_ok=True)
		receipt_path = local / RECEIPTS_NAME
		(local / METADATA_NAME).write_text(json.dumps({
			'session_id': session_id, 'start_id': start_id,
			'profile': str(profile), 'endpoint': endpoint,
			'receipt_path': str(receipt_path),
		}), encoding='utf-8')
		receipts = [] if report is None else [{
			'session_id': session_id, 'start_id': start_id,
			'created_at': '2026-01-01T00:00:00+00:00', 'report': report,
		}]
		receipt_path.write_text(json.dumps({
			'session_id': session_id, 'start_id': start_id, 'receipts': receipts,
		}), encoding='utf-8')

	def test_ordinary_session_and_malformed_or_outside_receipts_are_rejected(self):
		with self.assertRaisesRegex(RuntimeError, 'not enabled'):
			command_error_reports({'session_id': 'normal', 'profile': 'profile'})
		with tempfile.TemporaryDirectory() as temp:
			profile = Path(temp) / 'fman-ui' / 'session-1' / 'profile'
			local = profile / 'Local'
			local.mkdir(parents=True)
			metadata = {'session_id': 'session-1', 'profile': str(profile),
				'start_id': 'start-1', 'endpoint': 'http://127.0.0.1:1234',
				'receipt_path': str(Path(temp) / 'outside.json')}
			(local / 'CommandErrorFixture.json').write_text(
				json.dumps(metadata), encoding='utf-8')
			with patch.dict(os.environ, {'TEMP': temp}):
				with self.assertRaisesRegex(RuntimeError, 'metadata is invalid'):
					read_receipts(profile, 'session-1', 'start-1',
						'http://127.0.0.1:1234')

	def test_failed_fixture_startup_removes_only_its_session(self):
		with tempfile.TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui'
			outside = Path(temp) / 'outside.txt'
			outside.write_text('keep', encoding='utf-8')
			with patch.dict(os.environ, {'TEMP': temp}), \
				patch.object(fman_ui, '_root', return_value=root), \
				patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
				patch.object(fman_ui, '_reserve_port', return_value=45678), \
				patch.object(fman_ui, 'make_pane_fixtures', return_value=(
					Path(temp) / 'left', Path(temp) / 'right', None, None)), \
				patch.object(fman_ui, '_start_fman',
					side_effect=RuntimeError('startup failed')):
				with self.assertRaisesRegex(RuntimeError, 'startup failed'):
					fman_ui._launch(parser().parse_args([
						'launch', '--command-error-fixture']))
			self.assertEqual([], list(root.glob('*/')))
			self.assertEqual('keep', outside.read_text(encoding='utf-8'))

	def test_restart_refreshes_fixture_start_metadata(self):
		with tempfile.TemporaryDirectory() as temp:
			root = Path(temp) / 'fman-ui' / 'session-1'
			profile = root / 'profile'
			profile.mkdir(parents=True)
			session = {
				'session_id': 'session-1', 'profile': str(profile),
				'left': str(Path(temp) / 'left'), 'right': str(Path(temp) / 'right'),
				'port': 47447, 'token_path': str(profile / 'Local' / 'token'),
				'command_error_fixture': {
					'session_id': 'session-1', 'profile': str(profile),
					'command': FIXTURE_COMMAND,
					'endpoint': 'http://127.0.0.1:1234', 'start_id': 'old-start',
				},
			}
			process = SimpleNamespace(pid=123)
			with patch.object(fman_ui, '_root', return_value=Path(temp) / 'fman-ui'), \
				patch.object(fman_ui, 'detached_popen', return_value=process), \
				patch.object(fman_ui, 'process_start_time', return_value=1.0), \
				patch.object(fman_ui, 'fman_process_identity',
					return_value=(124, 2.0)), \
				patch.object(fman_ui, '_wait_for_state', return_value={'ok': True}), \
				patch.object(fman_ui, 'read_startup_prompts', return_value={}), \
				patch.object(fman_ui, '_api', return_value={}), \
				patch.object(command_error_fixture, 'read_startup_metadata',
					return_value=CommandErrorFixtureMetadata(
						'session-1', str(profile), FIXTURE_COMMAND,
						str(profile / 'Local' / RECEIPTS_NAME),
						'http://127.0.0.1:1235', 'new-start')):
				fman_ui._start_fman(session, root)
			self.assertEqual('new-start', session['command_error_fixture']['start_id'])
			self.assertEqual('http://127.0.0.1:1235',
				session['command_error_fixture']['endpoint'])

	def test_missing_receiver_metadata_kills_the_started_fman(self):
		session = {'session_id': 'session-1', 'profile': 'profile', 'pid': 123,
			'start_time': 1.0, 'command_error_fixture': {'start_id': 'old'}}
		killed = []
		with patch.object(command_error_fixture, 'read_startup_metadata',
				side_effect=RuntimeError('receiver did not initialize')):
			with self.assertRaisesRegex(RuntimeError, 'did not initialize'):
				command_error_fixture.refresh_startup_metadata(
					session, lambda pid, start: killed.append((pid, start)))
			session.update(fman_pid=124, fman_start_time=2.0)
			with self.assertRaises(RuntimeError):
				command_error_fixture.refresh_startup_metadata(
					session, lambda pid, start: killed.append((pid, start)))
		self.assertEqual([(123, 1.0), (124, 2.0)], killed)
		self.assertEqual({'start_id': 'old'}, session['command_error_fixture'])

	def test_close_and_stale_reaping_remove_session_owned_fixture_files(self):
		with tempfile.TemporaryDirectory() as temp:
			for action in ('close', 'stale'):
				root = Path(temp) / ('session-' + action)
				profile = root / 'profile'
				root.mkdir()
				fixture = prepare_fixture(
					profile, Path(__file__).resolve().parents[1], root.name)
				(root / session_reaper.SESSION_FILE).write_text(json.dumps({
					'session_id': root.name, 'profile': str(profile),
					'command_error_fixture': fixture.to_dict(),
				}), encoding='utf-8')
				with without_real_recycle_bin():
					if action == 'close':
						session_reaper.close_session(root)
					else:
						with patch.object(
								session_reaper, 'is_stale', return_value=True):
							session_reaper.reap_stale(Path(temp), 100)
				self.assertFalse(root.exists())
				self.assertFalse(profile.exists())
