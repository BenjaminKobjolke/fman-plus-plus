"""Verify driver launch isolation, restart readiness and sync state readout."""

import contextlib
from dataclasses import is_dataclass
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import fman_ui
import restart
from launch_setup import fman_environment
from startup_fixtures import wait_for_fixtures


_FLAG = '--sync-fixture'
_STATE = 'sync-fixture-state'
_PREPARE = 'sync-fixture-prepare'
_HOLD = 'sync-fixture-hold'
_RELEASE = 'sync-fixture-release'
_MARKER = 'FMAN_UI_SYNC_PROFILE'
_MANUAL = 'FMAN_MANUAL_SYNC_PROFILE'
_KEYRING = 'PYTHON_KEYRING_BACKEND'
_NULL_KEYRING = 'keyring.backends.null.Keyring'
_PLUGIN = Path('Plugins/User/DemoAccount/demo_account')
_FIXTURE = Path('Local/SyncFixture')


class SyncFixtureArgsTest(TestCase):
	def test_controls_require_session_and_known_choices(self):
		parser = fman_ui._parser()
		session = ['--session', uuid4().hex]
		for action, options in (
			(_PREPARE, ['--scenario', 'plugins-changed']),
			(_HOLD, ['--target', 'settings']),
			(_RELEASE, []),
		):
			with self.subTest(action=action):
				args = parser.parse_args([action, *options, *session])
				self.assertEqual(action, args.action)
				self.assertEqual(session[1], args.session)
				with contextlib.redirect_stderr(io.StringIO()):
					with self.assertRaises(SystemExit):
						parser.parse_args([action, *options])
		for action, option in ((_PREPARE, '--scenario'), (_HOLD, '--target')):
			with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(
				SystemExit,
			):
				parser.parse_args([action, *session, option, 'unknown'])

	def test_opt_in_and_explicit_session(self):
		parser = fman_ui._parser()
		self.assertFalse(parser.parse_args(['launch']).sync_fixture)
		self.assertTrue(parser.parse_args(['launch', _FLAG]).sync_fixture)
		with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
			parser.parse_args([_STATE])
		session_id = uuid4().hex
		args = parser.parse_args([_STATE, '--session', session_id])
		self.assertEqual((_STATE, session_id), (args.action, args.session))

	def test_conflicts_refused_before_session_creation(self):
		for flags in (
			['--demo', '16'], ['--first-start'], ['--plugin-info-fixtures'],
			['--plugin-update-fixtures'],
			['--core-settings', '{"check_plugin_updates_on_startup":true}'],
		):
			with self.subTest(flags=flags), patch.object(fman_ui, '_root') as root:
				args = fman_ui._parser().parse_args(['launch', _FLAG, *flags])
				with self.assertRaisesRegex(ValueError, _FLAG):
					fman_ui._launch(args)
				root.assert_not_called()

	def test_other_fixture_flags_and_explicitly_disabled_updates(self):
		parser = fman_ui._parser()
		for option in ('plugin-info-fixtures', 'plugin-update-fixtures',
				'command-error-fixture', 'binding-conflict-plugin'):
			args = parser.parse_args(['launch', '--' + option])
			self.assertTrue(getattr(args, option.replace('-', '_')))
		fman_ui.validate_launch_args(parser.parse_args([
			'launch', _FLAG, '--core-settings',
			'{"check_plugin_updates_on_startup":false}',
		]))


class SyncFixtureLaunchTest(TestCase):
	def setUp(self):
		self.temp = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.root = self.temp / 'fman-ui'
		self.enterContext(patch.dict(os.environ, {'TEMP': str(self.temp)}))
		self.enterContext(patch.object(fman_ui, 'reap_stale'))
		self.enterContext(patch.object(fman_ui, '_reserve_port', return_value=34567))
		self.enterContext(patch.object(fman_ui, 'detached_popen'))
		self.enterContext(patch.object(
			fman_ui, 'describe_build', return_value=_Build()))

	def test_ordinary_launch_stages_nothing_and_clears_inherited_markers(self):
		with patch.object(fman_ui, '_start_fman'), patch.dict(os.environ, {
			_MARKER: 'stale', _MANUAL: 'manual', _KEYRING: 'existing.backend',
		}):
			session = fman_ui._launch(fman_ui._parser().parse_args(['launch']))
			environment = fman_environment(session)
		profile = Path(session['profile'])
		self.assertNotIn('sync_fixture', session)
		self.assertFalse((profile / _PLUGIN).exists())
		self.assertFalse((profile / _FIXTURE).exists())
		self.assertIsNone(environment.get(_MARKER))
		self.assertIsNone(environment.get(_MANUAL))
		self.assertEqual('existing.backend', environment[_KEYRING])

	def test_checkout_and_frozen_stage_the_same_private_package(self):
		for kind in ('checkout', 'frozen'):
			with (
				self.subTest(kind=kind),
				patch.object(fman_ui, 'launch_kind_fields', return_value={
					'launch_kind': kind,
				}),
				patch.object(fman_ui, '_start_fman'),
			):
				session = fman_ui._launch(
					fman_ui._parser().parse_args(['launch', _FLAG]))
				profile = Path(session['profile'])
				self.assertIs(session['sync_fixture'], True)
				self.assertTrue((profile / _PLUGIN / 'driver_sync.py').is_file())
				owner = (profile / _FIXTURE / 'owner.json').read_text('utf-8')
				self.assertEqual(session['session_id'], json.loads(owner)['session_id'])
				self.assertFalse((profile / _FIXTURE / 'state.json').exists())
				with patch.dict(os.environ, {_MANUAL: 'stale', 'PYTHONPATH': 'stale'}):
					environment = fman_environment(session)
				self.assertEqual(str(profile.resolve()), environment[_MARKER])
				self.assertEqual(str(profile), environment['FMAN_DATA_DIRECTORY'])
				self.assertEqual(_NULL_KEYRING, environment[_KEYRING])
				self.assertIsNone(environment.get(_MANUAL))
				self.assertEqual(kind == 'checkout', 'PYTHONPATH' in environment)

	def test_missing_fixture_at_start_stops_process_and_removes_only_its_profile(self):
		sibling = self.root / uuid4().hex
		sibling.mkdir(parents=True)

		def start(session, _session_root):
			session.update(pid=1234, start_time=42.0)
			wait_for_fixtures(session, {}, {}, _unexpected_api,
				open_folders=False, clock=iter((0, 10)).__next__)

		with (
			patch.object(fman_ui, '_start_fman', side_effect=start),
			patch('launch_setup.kill_process') as kill,
		):
			with self.assertRaisesRegex(RuntimeError, 'Sync fixture.*start'):
				fman_ui._launch(fman_ui._parser().parse_args(['launch', _FLAG]))
		kill.assert_called_once_with(1234, 42.0)
		self.assertEqual([sibling], list(self.root.iterdir()))


class SyncFixtureStateTest(TestCase):
	def setUp(self):
		self.temp = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.enterContext(patch.dict(os.environ, {'TEMP': str(self.temp)}))
		session_id = uuid4().hex
		self.profile = self.temp / 'fman-ui' / session_id / 'profile'
		self.session = {
			'session_id': session_id, 'profile': str(self.profile),
			'sync_fixture': True, 'pid': 123, 'fman_pid': 456,
		}
		self.path = self.profile / _FIXTURE / 'state.json'
		self.path.parent.mkdir(parents=True)
		self.start_id = uuid4().hex
		self.data = {
			'session_id': session_id, 'start_id': self.start_id, 'pid': 456,
			'commands': [{
				'command': 'SyncSettings', 'phase': 'start',
				'sequence': 1, 'invocation': 1,
			}],
			'dialogs': [{
				'title': 'Title', 'text': 'Dialog', 'informative_text': '',
				'detailed_text': '',
			}],
			'startup': {
				'message_id': 1, 'status_history': ['Hello'],
				'history_complete': True, 'dialog_count': 1,
			},
			'request_counts': {'settings:get': 2},
			'document_revisions': {'windows/command-keywords': 1}, 'hold': 'idle',
			'hold_id': None, 'preparation': None,
		}

	def _write(self, **overrides):
		self.path.write_text(json.dumps({**self.data, **overrides}), 'utf-8')

	def _dispatch(self, session=None):
		args = fman_ui._parser().parse_args([
			_STATE, '--session', self.session['session_id'],
		])
		return fman_ui.dispatch(
			args, self.session if session is None else session,
			_unexpected_api, _unexpected_api,
		)

	def test_typed_state_and_dispatch_leave_dialogs_visible(self):
		from sync_fixture import read_fixture_state

		self._write()
		dialog = {'text': 'Unexpected dialog'}
		state = wait_for_fixtures(
			self.session, {}, {'dialog': dialog}, _unexpected_api, open_folders=False,
		)
		self.assertEqual(dialog, state['startup_prompts']['dialog'])
		snapshot = read_fixture_state(self.session)
		self.assertTrue(is_dataclass(snapshot))
		self.assertEqual(456, snapshot.pid)
		self.assertEqual('start', snapshot.commands[0].phase)
		self.assertEqual('Dialog', snapshot.dialogs[0].text)
		self.assertEqual(['Hello'], snapshot.startup.status_history)
		self.assertEqual(self.data, self._dispatch())

	def test_command_refuses_ordinary_session(self):
		with self.assertRaisesRegex(RuntimeError, 'not enabled'):
			self._dispatch(dict(self.session, sync_fixture=False))

	def test_prepare_passes_empty_arguments_and_waits_for_matching_request(self):
		self._confirm()
		control = self.path.with_name('control.json')
		requests = []
		stale_id = uuid4().hex

		def invoke(session, method, path, payload):
			self.assertEqual(self.session, session)
			self.assertEqual(('POST', '/v1/command'), (method, path))
			self.assertEqual({'name': 'prepare_sync_fixture', 'args': {}}, payload)
			data = json.loads(control.read_text('utf-8'))
			request = data['preparation']
			self.assertEqual(self.start_id, data['start_id'])
			self.assertEqual('settings-changed', request['scenario'])
			requests.append(request['request_id'])
			self._write(preparation={'request_id': stale_id, 'error': None})

		def confirm(_delay):
			self._write(preparation={'request_id': requests[-1], 'error': None})

		options = ('--scenario', 'settings-changed')
		with patch('sync_fixture.sleep', side_effect=confirm) as pause:
			first = self._control(_PREPARE, *options, api=invoke)
			second = self._control(_PREPARE, *options, api=invoke)
		self.assertEqual([first['request_id'], second['request_id']], requests)
		self.assertNotEqual(*requests)
		self.assertEqual(2, pause.call_count)

	def test_prepare_reports_matching_failure_and_bounds_missing_confirmation(self):
		self._confirm()
		path = self.path.with_name('control.json')

		def refuse(*_args):
			request = json.loads(path.read_text('utf-8'))['preparation']
			self._write(preparation={
				'request_id': request['request_id'], 'error': 'Sync is still running.',
			})

		options = ('--scenario', 'plugins-changed')
		with self.assertRaisesRegex(RuntimeError, 'Sync is still running'):
			self._control(_PREPARE, *options, api=refuse)
		with patch('sync_fixture.monotonic', side_effect=(0, 15)):
			with self.assertRaisesRegex(
				RuntimeError, 'did not finish within 15 seconds',
			):
				self._control(_PREPARE, *options, api=lambda *_args: {'ok': True})
		self.assertIsNone(json.loads(path.read_text('utf-8'))['preparation'])

	def test_controls_refuse_ordinary_sessions_and_hold_uses_only_control_file(self):
		self._confirm()
		for action, options in (
			(_PREPARE, ('--scenario', 'up-to-date')),
			(_HOLD, ('--target', 'plugins')),
			(_RELEASE, ()),
		):
			with self.subTest(action=action), self.assertRaisesRegex(
				RuntimeError, 'not enabled',
			):
				self._control(action, *options, session=dict(
					self.session, sync_fixture=False,
				))
		hold = self._control(_HOLD, '--target', 'plugins')
		path = self.path.with_name('control.json')
		control = json.loads(path.read_text('utf-8'))
		self.assertEqual(self.start_id, control['start_id'])
		self.assertEqual(
			{'request_id': hold['hold_id'], 'target': 'plugins'}, control['hold'],
		)
		self.assertEqual('idle', json.loads(self.path.read_text('utf-8'))['hold'])
		with self.assertRaisesRegex(RuntimeError, 'already armed'):
			self._control(_HOLD, '--target', 'settings')
		with self.assertRaisesRegex(RuntimeError, 'matching --session'):
			self._control(_RELEASE, session=dict(self.session, session_id=uuid4().hex))
		self._control(_RELEASE)
		self.assertIsNone(json.loads(path.read_text('utf-8'))['hold'])

	def _confirm(self):
		self.session['sync_fixture_start_id'] = self.start_id
		self._write()

	def _control(self, action, *options, api=None, session=None):
		args = fman_ui._parser().parse_args([
			action, '--session', self.session['session_id'], *options,
		])
		return fman_ui.dispatch(
			args, self.session if session is None else session,
			_unexpected_api if api is None else api, _unexpected_api,
		)

	def test_command_refuses_missing_malformed_foreign_and_stale_state(self):
		self.session['sync_fixture_start_id'] = self.start_id
		with self.assertRaisesRegex(RuntimeError, 'Sync fixture state'):
			self._dispatch()
		self.path.write_text('{ malformed', 'utf-8')
		with self.assertRaisesRegex(RuntimeError, 'Sync fixture state'):
			self._dispatch()
		for override in (
			{'session_id': uuid4().hex}, {'start_id': uuid4().hex}, {'pid': 123},
			{'pid': True}, {'commands': [{}]}, {'dialogs': ['dialog']},
			{'startup': dict(self.data['startup'], history_complete=1)},
			{'request_counts': {'settings:get': -1}},
			{'document_revisions': {'windows/command-keywords': True}},
			{'hold': 'held'}, {'hold_id': self.start_id},
			{'preparation': {'request_id': 'invalid'}},
		):
			with self.subTest(override=override):
				self._write(**override)
				with self.assertRaisesRegex(RuntimeError, 'Sync fixture state'):
					self._dispatch()

	def test_readiness_retries_sharing_denial_and_wrong_pid(self):
		self._write(pid=self.session['pid'])
		read_text = Path.read_text
		denials = [PermissionError('sharing violation')]

		def read(path, *args, **kwargs):
			if path == self.path and denials:
				raise denials.pop()
			return read_text(path, *args, **kwargs)

		sleeps = []

		def sleep(delay):
			sleeps.append(delay)
			if len(sleeps) == 2:
				self._write()

		with patch.object(Path, 'read_text', new=read):
			wait_for_fixtures(self.session, {}, {}, _unexpected_api,
				open_folders=False, clock=lambda: 0, sleep=sleep)
		self.assertEqual(2, len(sleeps))
		self.assertEqual(self.start_id, self.session['sync_fixture_start_id'])

	def test_restart_with_restore_panes_waits_for_a_new_start_even_if_pid_reused(self):
		self._write()
		self.session['sync_fixture_start_id'] = self.start_id
		new_start_id = uuid4().hex

		def start(session, _session_root, *, open_launch_folders):
			self.assertFalse(open_launch_folders)
			self.assertEqual(_NULL_KEYRING, fman_environment(session)[_KEYRING])
			return wait_for_fixtures(session, {}, {}, _unexpected_api,
				open_folders=False, clock=lambda: 0,
				sleep=lambda _delay: self._write(start_id=new_start_id))

		args = fman_ui._parser().parse_args([
			'restart', '--session', self.session['session_id'], '--restore-panes',
		])
		with (
			patch.object(restart, 'observe_stop'),
			patch.object(fman_ui, '_read_current', return_value=self.session),
			patch.object(fman_ui, '_start_fman', side_effect=start),
		):
			fman_ui._run(args)
		self.assertEqual(new_start_id, self.session['sync_fixture_start_id'])
		self.assertEqual(new_start_id, self._dispatch()['start_id'])


class _Build:
	def to_dict(self):
		return {}


def _unexpected_api(*_args):
	raise AssertionError('The fixture state read should not call fman.')


SYNC_FIXTURE_TESTS = (SyncFixtureArgsTest, SyncFixtureLaunchTest, SyncFixtureStateTest)
