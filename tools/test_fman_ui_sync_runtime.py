"""Exercise the staged DemoAccount entry point and its startup evidence."""

import json
import os
import shutil
import sys
import unittest
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import keyring
from PyQt5.QtCore import QEvent
from PyQt5.QtWidgets import QApplication, QMessageBox


_REPO = Path(__file__).resolve().parents[1]
_DEMO = _REPO / 'tools/create_media/DemoAccount/demo_account'
_CORE = _REPO / 'src/main/resources/base/Plugins/Core'
_FMAN = _REPO / 'src/main/python'
_PLUGIN = Path('Plugins/User/DemoAccount/demo_account')
_STORAGE = Path('Local/SyncFixture')
_MARKER = 'FMAN_UI_SYNC_PROFILE'
_DATA_DIRECTORY = 'FMAN_DATA_DIRECTORY'
_KEYRING_BACKEND = 'PYTHON_KEYRING_BACKEND'
_NULL_KEYRING = 'keyring.backends.null.Keyring'


class _Window:
	"""Provide the window's status evidence without opening a native window."""

	def __init__(self):
		self.message_id = 0
		self.history = deque(maxlen=20)

	def show_status(self, text):
		self.message_id += 1
		self.history.append(text)

	def get_status_history(self):
		return list(self.history)

	def get_status_snapshot(self):
		return SimpleNamespace(message_id=self.message_id)


class SyncRuntimeTest(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		with patch.object(sys, 'path', [str(_FMAN), str(_CORE), *sys.path]):
			import fman
			from core import fman_account, fman_api
			from core.commands import fman_account as commands
			from fman.impl.plugins import CommandCallback

		cls.fman = fman
		cls.account = fman_account
		cls.api = fman_api
		cls.commands = commands
		cls.command_callback = CommandCallback
		cls.app = QApplication.instance() or QApplication(['sync-runtime-test'])

	def setUp(self):
		self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.profile = self._stage_profile()
		self.window = _Window()
		self.callback = self.command_callback(SimpleNamespace(track=lambda *_: None))
		context = SimpleNamespace(
			app=self.app, main_window=self.window, command_callback=self.callback,
		)
		self.enterContext(
			patch.object(self.fman, '_get_app_ctxt', return_value=context),
		)
		self.enterContext(patch.object(self.commands, '_STARTUP_SYNC_STARTED', False))
		self.enterContext(patch.dict(os.environ))
		self.enterContext(patch('keyring.core._keyring_backend', None))
		self.enterContext(
			patch('keyring.core.init_backend', side_effect=AssertionError),
		)
		self.network = self.enterContext(
			patch.object(self.api.requests, 'Session', side_effect=AssertionError),
		)
		self.original_init = self.api.FmanApiClient.__init__
		self.original_browser = self.account.QDesktopServices
		self.addCleanup(self._stop)

	def test_refuses_unowned_profiles_before_installing_or_writing(self):
		foreign_profile = self._stage_profile()
		owner = self.profile / _STORAGE / 'owner.json'
		original_owner = owner.read_text(encoding='utf-8')
		cases = (
			({_MARKER: ''}, original_owner, None),
			({_MARKER: str(foreign_profile)}, original_owner, None),
			({_DATA_DIRECTORY: str(foreign_profile)}, original_owner, None),
			({}, '{"session_id": "some-other-session"}', None),
			({}, '{ damaged', None),
			({_KEYRING_BACKEND: ''}, original_owner, None),
			({}, original_owner, foreign_profile / _PLUGIN / '__init__.py'),
		)
		for environment, ownership, plugin_file in cases:
			with self.subTest(environment=environment, ownership=ownership,
			                  plugin_file=plugin_file):
				owner.write_text(ownership, encoding='utf-8')
				self._assert_refused(environment, plugin_file)

	def test_refuses_fixture_and_core_paths_linked_outside_the_session(self):
		external = self.root / 'external'
		external.mkdir()
		state = self.profile / _STORAGE / 'state.json'
		settings = self.profile / 'Plugins/User/Settings'
		settings.mkdir()
		real_resolve = Path.resolve

		# Emulate links without requiring Windows symlink privileges.
		for link in (state, settings):
			def resolve(path, *args, **kwargs):
				return external if path == link else real_resolve(path, *args, **kwargs)

			with patch.object(Path, 'resolve', resolve):
				with patch.object(Path, 'is_junction', lambda path: path == link):
					self._assert_refused()
		self.assertEqual(list(external.iterdir()), [])

	def test_refuses_damaged_or_foreign_state_and_documents_before_activation(self):
		for name, payload in (
			('state.json', '{'),
			('state.json', json.dumps({'session_id': self.profile.parent.name})),
			('state.json', '{"session_id": "foreign"}'),
			('documents.json', '{'),
		):
			with self.subTest(name=name, payload=payload):
				path = self.profile / _STORAGE / name
				path.write_text(payload, encoding='utf-8')
				self._assert_refused()
				self.assertEqual(path.read_text(encoding='utf-8'), payload)
				path.unlink()

	def test_installs_fake_account_before_signing_in_and_preserves_sync_defaults(self):
		save_token = self.account.save_token

		def check_substitutions(token):
			self.assertEqual(type(keyring.get_keyring()).__name__, '_MemoryKeyring')
			self.assertEqual(self.api.FmanApiClient(token).get_plugin_list(), ())
			save_token(token)

		with patch.object(self.account, 'save_token', side_effect=check_substitutions):
			with patch('core.settings.save_setting') as save_setting:
				self._start()
		save_setting.assert_not_called()
		self.assertTrue(self.account.is_signed_in())
		self.assertIsNotNone(self.account.signed_in_client())
		self.assertFalse(self.commands._STARTUP_SYNC_STARTED)
		self.network.assert_not_called()
		state = self._state()
		self.assertEqual(state['pid'], os.getpid())
		self.assertEqual(state['session_id'], self.profile.parent.name)
		self.assertNotIn(self.account.load_token(), json.dumps(state))
		self.assertEqual(state['commands'], [])
		self.assertEqual(state['dialogs'], [])
		self.assertIsNone(state['startup'])
		self.assertEqual(state['hold'], 'idle')

	def test_reopen_keeps_documents_but_starts_with_fresh_observations(self):
		self._start()
		client = self.account.signed_in_client()
		doc = client.put_settings(
			'Windows', 'command_keywords', None, {'copy': ['one']},
		)
		self.callback.before_command('SyncSettings')
		first = self._state()
		self.assertEqual(first['document_revisions'], {'Windows/command_keywords': 1})
		self.assertEqual(first['request_counts']['settings:put'], 1)
		control = self.profile / _STORAGE / 'control.json'
		previous_control = json.dumps({
			'start_id': first['start_id'],
			'hold': {'request_id': uuid4().hex, 'target': 'settings'},
		})
		control.write_text(previous_control, encoding='utf-8')
		self._stop()
		self.assertFalse(self.account.is_signed_in())

		self._start()
		second = self._state()
		self.assertNotEqual(second['start_id'], first['start_id'])
		self.assertEqual(second['document_revisions'], first['document_revisions'])
		self.assertEqual(second['request_counts'], {})
		self.assertEqual(second['commands'], [])
		self.assertEqual(second['dialogs'], [])
		self.assertIsNone(second['startup'])
		self.assertEqual(second['hold'], 'idle')
		self.assertEqual(control.read_text(encoding='utf-8'), previous_control)
		client = self.account.signed_in_client()
		self.assertEqual(client.get_settings('Windows', 'command_keywords'), doc)
		self.assertEqual('idle', self._state()['hold'])

	def test_preparation_refuses_startup_and_running_commands(self):
		plugin = self._start()
		result = self._prepare(plugin, 'settings-changed')
		self.assertRegex(result['error'], 'startup')
		self._finish_startup()
		self.callback.before_command('SyncSettings')
		result = self._prepare(plugin, 'settings-changed')
		self.assertRegex(result['error'], 'running')
		self.callback.after_command('SyncSettings')
		self.assertFalse((self.profile / _STORAGE / 'documents.json').exists())

	def test_scenarios_repeat_and_keep_expected_history(self):
		from core.plugin_list import PluginOs, entry_for_installed
		from core.settings_sync import SyncedSettingsKind
		from core.settings_sync_runner import sync_settings

		plugin = self._start()
		self._finish_startup()
		client = self.account.signed_in_client()
		platform = PluginOs(self.fman.PLATFORM).value
		kind = SyncedSettingsKind.COMMAND_KEYWORDS
		first = self._prepare(plugin, 'up-to-date')
		self.assertIsNone(first['error'])
		history = self.profile / 'Local' / 'Settings Sync.json'
		previous = client.get_settings(platform, kind.value)
		for _ in range(2):
			saved_history = history.read_bytes()
			result = self._prepare(plugin, 'settings-changed')
			self.assertIsNone(result['error'])
			current = client.get_settings(platform, kind.value)
			self.assertEqual(previous.revision + 1, current.revision)
			self.assertNotEqual(previous.content, current.content)
			self.assertEqual(saved_history, history.read_bytes())
			self.assertEqual('Settings sync: updated command keywords',
				sync_settings(client, (kind,)))
			previous = current
			result = self._prepare(plugin, 'plugins-changed')
			self.assertIsNone(result['error'])
			self.assertEqual((), client.get_plugin_list())
			local_plugins = self.profile / 'Plugins/Third-party'
			[fixture] = list(local_plugins.iterdir())
			entry = entry_for_installed(fixture)
			self.assertEqual('catalog', entry.source.value)
			self.assertEqual([], self._plugin_history()['synced_names'])
			result = self._prepare(plugin, 'up-to-date')
			self.assertIsNone(result['error'])
			self.assertEqual((entry,), client.get_plugin_list())
			self.assertEqual([entry.name], self._plugin_history()['synced_names'])
			self.assertEqual('Settings are up to date', sync_settings(client, (kind,)))

	def test_hold_releases_only_one_matching_read_and_allows_ui_events(self):
		self._start()
		client = self.account.signed_in_client()
		request_id = self._arm_hold('plugins')
		client.get_settings('Windows', 'command_keywords')
		self.assertEqual('idle', self._state()['hold'])
		with ThreadPoolExecutor(max_workers=2) as worker:
			held = worker.submit(client.get_plugin_list)
			try:
				self._wait_for_hold('held')
				self.assertFalse(held.done())
				self.assertEqual(request_id, self._state()['hold_id'])
				self.assertEqual((), worker.submit(client.get_plugin_list).result(3))
				box = QMessageBox()
				box.setText('While held')
				self.app.sendEvent(box, QEvent(QEvent.Show))
				self.assertEqual('While held', self._state()['dialogs'][-1]['text'])
			finally:
				self._write_control()
			self.assertEqual((), held.result(3))
		self.assertEqual('released', self._state()['hold'])

	def test_hold_timeout_fails_one_read_and_is_not_reused(self):
		plugin = self._start()
		client = self.account.signed_in_client()
		request_id = self._arm_hold('plugins')
		with patch(f'{plugin.__name__}.driver_sync_observer._HOLD_TIMEOUT_S', 0):
			with self.assertRaises(self.api.FmanApiError):
				client.get_plugin_list()
			self.assertEqual((), client.get_plugin_list())
		self.assertEqual('timed-out', self._state()['hold'])
		self.assertEqual(request_id, self._state()['hold_id'])

	def test_quit_ends_a_held_request(self):
		self._start()
		client = self.account.signed_in_client()
		self._arm_hold('settings')
		with ThreadPoolExecutor(max_workers=1) as worker:
			held = worker.submit(client.get_settings, 'Windows', 'command_keywords')
			try:
				self._wait_for_hold('held')
			finally:
				self._stop()
			with self.assertRaises(self.api.FmanApiError):
				held.result(3)
		self.assertEqual('cancelled', self._state()['hold'])

	def _finish_startup(self):
		self._finish_command('SyncSettings')
		self._finish_command('SyncPlugins')
		self.app.processEvents()

	def _write_control(self, **requests):
		path = self.profile / _STORAGE / 'control.json'
		temporary = path.with_suffix('.tmp')
		temporary.write_text(json.dumps({
			'start_id': self._state()['start_id'], **requests,
		}), encoding='utf-8')
		temporary.replace(path)

	def _prepare(self, plugin, scenario):
		request_id = uuid4().hex
		self._write_control(
			preparation={'request_id': request_id, 'scenario': scenario},
		)
		plugin.PrepareSyncFixture(self.window)()
		result = self._state()['preparation']
		self.assertEqual(request_id, result['request_id'])
		return result

	def _arm_hold(self, target):
		request_id = uuid4().hex
		self._write_control(hold={'request_id': request_id, 'target': target})
		return request_id

	def _wait_for_hold(self, expected):
		deadline = monotonic() + 3
		while monotonic() < deadline:
			if self._state()['hold'] == expected:
				return
			sleep(.01)
		self.fail(f'Sync request did not reach {expected}.')

	def _plugin_history(self):
		path = self.profile / 'Local' / 'Plugin Sync.json'
		return json.loads(path.read_text(encoding='utf-8'))

	def test_an_independent_profile_has_an_empty_account(self):
		self._start()
		self.account.signed_in_client().put_settings(
			'Windows', 'command_keywords', None, {'copy': ['one']},
		)
		first_profile = self.profile
		first_state = self._state()
		self._stop()

		self.profile = self._stage_profile()
		self._start()
		second = self._state()
		self.assertNotEqual(second['session_id'], first_state['session_id'])
		self.assertNotEqual(second['start_id'], first_state['start_id'])
		client = self.account.signed_in_client()
		self.assertIsNone(client.get_settings('Windows', 'command_keywords'))
		self.assertEqual(self._state(first_profile), first_state)

	def test_pairs_worker_callbacks_and_captures_startup_history_and_dialogs(self):
		self._start()
		box = QMessageBox()
		box.setText('Test dialog')
		box.setInformativeText('More details')
		box.setDetailedText(f'Token: {self.account.load_token()}')
		with ThreadPoolExecutor(max_workers=1) as worker:
			worker.submit(self._finish_command, 'SyncPlugins').result(timeout=3)
			self.app.processEvents()
			self.assertIsNone(self._state()['startup'])
			self.window.show_status('Test status')
			self.app.sendEvent(box, QEvent(QEvent.Show))
			worker.submit(self._finish_command, 'SyncSettings').result(timeout=3)
		self.app.processEvents()
		state = self._state()
		self.assertEqual(
			[(e['command'], e['phase'], e['sequence'], e['invocation'])
			 for e in state['commands']],
			[('SyncPlugins', 'start', 1, 1), ('SyncPlugins', 'end', 2, 1),
			 ('SyncSettings', 'start', 3, 3), ('SyncSettings', 'end', 4, 3)],
		)
		self.assertEqual(state['dialogs'][0]['text'], 'Test dialog')
		self.assertEqual(state['dialogs'][0]['informative_text'], 'More details')
		self.assertEqual(state['dialogs'][0]['detailed_text'], 'Token: <redacted>')
		self.assertEqual(state['startup'], {
			'message_id': 1, 'status_history': ['Test status'],
			'history_complete': True, 'dialog_count': 1,
		})
		self._stop()
		self._finish_command('SyncSettings')
		self.app.sendEvent(box, QEvent(QEvent.Show))
		self.app.processEvents()
		self.assertEqual(self._state(), state)

	def test_marks_startup_status_history_incomplete_after_eviction(self):
		self._start()
		for index in range(21):
			self.window.show_status(str(index))
		self._finish_command('SyncSettings')
		self._finish_command('SyncPlugins')
		self.app.processEvents()
		startup = self._state()['startup']
		self.assertEqual(startup['message_id'], 21)
		self.assertEqual(startup['status_history'], [str(i) for i in range(1, 21)])
		self.assertFalse(startup['history_complete'])

	def test_state_write_survives_a_transient_reader(self):
		self._start()
		replace = Path.replace
		attempts = []

		def replace_after_reader(path, target):
			attempts.append(target)
			if len(attempts) == 1:
				raise PermissionError('Reader briefly holds the state file')
			return replace(path, target)

		with patch.object(Path, 'replace', replace_after_reader):
			self.callback.before_command('SyncSettings')
		self.assertEqual(len(attempts), 2)
		self.assertEqual(self._state()['commands'][0]['command'], 'SyncSettings')

	def _finish_command(self, name):
		self.callback.before_command(name)
		self.callback.after_command(name)

	def _assert_refused(self, environment=None, plugin_file=None):
		before = set(self.profile.rglob('*.json'))
		with patch.object(keyring, 'set_keyring') as set_keyring:
			with self.assertRaises((RuntimeError, ValueError)):
				self._start(environment, plugin_file)
		set_keyring.assert_not_called()
		self.network.assert_not_called()
		self.assertIs(self.api.FmanApiClient.__init__, self.original_init)
		self.assertIs(self.account.QDesktopServices, self.original_browser)
		self.assertEqual(set(self.profile.rglob('*.json')), before)

	def _stage_profile(self):
		session = self.root / uuid4().hex
		profile = session / 'profile'
		shutil.copytree(_DEMO, profile / _PLUGIN, ignore=shutil.ignore_patterns(
			'__pycache__',
		))
		owned = profile / _STORAGE
		owned.mkdir(parents=True)
		(owned / 'owner.json').write_text(
			json.dumps({'session_id': session.name}), encoding='utf-8',
		)
		return profile

	def _start(self, environment=None, plugin_file=None):
		from core import plugin_installation, plugin_sync, settings_sync, user_bindings

		os.environ.update({
			_MARKER: str(self.profile), _DATA_DIRECTORY: str(self.profile),
			_KEYRING_BACKEND: _NULL_KEYRING, **(environment or {}),
		})
		for module in (self.fman, self.account, plugin_sync, settings_sync):
			self.enterContext(patch.object(module, 'DATA_DIRECTORY', str(self.profile)))
		self.enterContext(patch.object(plugin_installation, '_THIRDPARTY_PLUGINS_DIR',
			str(self.profile / 'Plugins/Third-party')))
		self.enterContext(patch('core.plugin_list.FMAN_VERSION', '1.0.0'))
		self.enterContext(patch.object(user_bindings, '_SETTINGS_PLUGIN',
			str(self.profile / 'Plugins/User/Settings')))
		self.enterContext(patch.object(user_bindings, '_reload_settings_plugin'))
		name = '_sync_runtime_' + uuid4().hex
		spec = spec_from_file_location(
			name, plugin_file or self.profile / _PLUGIN / '__init__.py',
		)
		module = module_from_spec(spec)
		sys.modules[name] = module
		self.addCleanup(self._clear_modules, name)
		spec.loader.exec_module(module)
		return module

	def _stop(self):
		self.app.aboutToQuit.emit()
		self.api.FmanApiClient.__init__ = self.original_init
		self.account.QDesktopServices = self.original_browser

	def _state(self, profile=None):
		return json.loads(((profile or self.profile) / _STORAGE / 'state.json')
		                  .read_text(encoding='utf-8'))

	@staticmethod
	def _clear_modules(name):
		for loaded in list(sys.modules):
			if loaded == name or loaded.startswith(name + '.'):
				del sys.modules[loaded]
