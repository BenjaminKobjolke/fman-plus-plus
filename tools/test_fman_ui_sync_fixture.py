"""Verify sync fixture arguments and driver launch isolation."""

import contextlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import fman_ui
from launch_cleanup import StaleSweepResult
from launch_setup import fman_environment
from startup_fixtures import wait_for_fixtures
from test_fman_ui_sync_fixture_state import (
	FIXTURE_DIRECTORY, NULL_KEYRING, SyncFixtureStateTest, unexpected_api,
)


_FLAG = '--sync-fixture'
_STATE = 'sync-fixture-state'
_PREPARE = 'sync-fixture-prepare'
_HOLD = 'sync-fixture-hold'
_RELEASE = 'sync-fixture-release'
_MARKER = 'FMAN_UI_SYNC_PROFILE'
_MANUAL = 'FMAN_MANUAL_SYNC_PROFILE'
_KEYRING = 'PYTHON_KEYRING_BACKEND'
_PLUGIN = Path('Plugins/User/DemoAccount/demo_account')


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
		self.enterContext(patch.object(fman_ui, 'reap_stale',
			return_value=StaleSweepResult()))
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
		self.assertFalse((profile / FIXTURE_DIRECTORY).exists())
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
				owner = (profile / FIXTURE_DIRECTORY / 'owner.json').read_text('utf-8')
				self.assertEqual(session['session_id'], json.loads(owner)['session_id'])
				self.assertFalse((profile / FIXTURE_DIRECTORY / 'state.json').exists())
				with patch.dict(os.environ, {_MANUAL: 'stale', 'PYTHONPATH': 'stale'}):
					environment = fman_environment(session)
				self.assertEqual(str(profile.resolve()), environment[_MARKER])
				self.assertEqual(str(profile), environment['FMAN_DATA_DIRECTORY'])
				self.assertEqual(NULL_KEYRING, environment[_KEYRING])
				self.assertIsNone(environment.get(_MANUAL))
				self.assertEqual(kind == 'checkout', 'PYTHONPATH' in environment)

	def test_missing_fixture_at_start_stops_process_and_removes_only_its_profile(self):
		sibling = self.root / uuid4().hex
		sibling.mkdir(parents=True)

		def start(session, _session_root):
			session.update(pid=1234, start_time=42.0)
			wait_for_fixtures(session, {}, {}, unexpected_api,
				open_folders=False, clock=iter((0, 10)).__next__)

		with (
			patch.object(fman_ui, '_start_fman', side_effect=start),
			patch('launch_setup.kill_process') as kill,
		):
			with self.assertRaisesRegex(RuntimeError, 'Sync fixture.*start'):
				fman_ui._launch(fman_ui._parser().parse_args(['launch', _FLAG]))
		kill.assert_called_once_with(1234, 42.0)
		self.assertEqual([sibling], list(self.root.iterdir()))


class _Build:
	def to_dict(self):
		return {}


SYNC_FIXTURE_TESTS = (SyncFixtureArgsTest, SyncFixtureLaunchTest, SyncFixtureStateTest)
