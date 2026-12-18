"""Coverage for demo 57's isolated plugin-update recording flow."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QApplication, QLabel, QListView

from fman.impl.widgets import MainWindow, MessageBox
from fman.impl.util.qt import UserRole


PROJECT_ROOT = Path(__file__).resolve().parents[5]
TOOLS_PATH = PROJECT_ROOT / 'tools' / 'fman_ui'
CORE_PATH = (
	PROJECT_ROOT / 'src' / 'main' / 'resources' / 'base' / 'Plugins' / 'Core'
)
if str(TOOLS_PATH) not in sys.path:
	sys.path.insert(0, str(TOOLS_PATH))
if str(CORE_PATH) not in sys.path:
	sys.path.insert(0, str(CORE_PATH))

CONNECTOR_AVAILABLE = (
	importlib.util.find_spec('automated_screenshot_connector') is not None
)
DEMO_ID = 57
DEMO_NAME = 'visual-plugin-updates'
STILLS = (
	'plugin-update-picker-dark',
	'plugin-update-prompt-dark',
	'plugin-update-picker-light',
	'plugin-update-prompt-light',
)


def _load_seeder():
	path = PROJECT_ROOT / 'tools' / 'create_media' / 'seed_plugin_update_demo.py'
	spec = importlib.util.spec_from_file_location('seed_plugin_update_demo', path)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class PluginUpdatesDemoTest(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def _profile(self, temporary):
		profile = Path(temporary) / 'fman-demo-profile'
		profile.mkdir()
		return profile

	def _seed(self, profile, demo_id=str(DEMO_ID)):
		seeder = _load_seeder()
		with patch('tempfile.gettempdir', return_value=str(profile.parent)), \
				patch.dict(os.environ, {
					'FMAN_DEMO_ID': demo_id,
					'FMAN_DATA_DIRECTORY': str(profile),
				}, clear=True):
			seeder.seed(profile)
		return seeder

	def test_seeder_only_writes_the_expected_recording_profile(self):
		seeder = _load_seeder()
		with tempfile.TemporaryDirectory() as temporary:
			profile = self._profile(temporary)
			with patch('tempfile.gettempdir', return_value=temporary), \
					patch.dict(os.environ, {
						'FMAN_DEMO_ID': str(DEMO_ID),
						'FMAN_DATA_DIRECTORY': str(profile),
					}, clear=True):
				seeder.seed(profile)
			manifest = profile / 'Local' / 'PluginUpdateFixtures' / 'manifest.json'
			data = json.loads(manifest.read_text(encoding='utf-8'))
			self.assertEqual(
				{item['name']: item['installed_version']
				 for item in data['plugins']},
				{
					'FmanOutdatedPluginFixture': 'v1.0.0',
					'FmanCurrentPluginFixture': 'v2.0.0',
				},
			)
			self.assertEqual(
				{item['name']: item['latest_version']
				 for item in data['plugins']},
				{
					'FmanOutdatedPluginFixture': 'v2.0.0',
					'FmanCurrentPluginFixture': 'v2.0.0',
				},
			)
			for item in data['plugins']:
				expected = 2 if 'Outdated' in item['name'] else 1
				self.assertEqual(len(item['releases']), expected)
				for release in item['releases']:
					self.assertTrue((manifest.parent / release['archive']).is_file())
			settings = json.loads(
				(profile / 'Local' / 'Settings.json').read_text(encoding='utf-8')
			)
			self.assertTrue(settings['scripting_api']['enabled'])
			self.assertTrue(settings['scripting_api']['automation'])
			self.assertEqual(settings['quicksearch_width'], 1100)
			core_settings = json.loads(
				(profile / 'Plugins' / 'User' / 'Settings'
				 / 'Core Settings.json').read_text(encoding='utf-8')
			)
			self.assertFalse(core_settings['check_plugin_updates_on_startup'])

	def test_seeder_refuses_wrong_demo_and_wrong_profile_before_writing(self):
		seeder = _load_seeder()
		with tempfile.TemporaryDirectory() as temporary:
			profile = self._profile(temporary)
			for demo_id, data_directory in (
				('56', str(profile)),
				(str(DEMO_ID), str(Path(temporary) / 'other-profile')),
			):
				with self.subTest(demo_id=demo_id), \
						patch('tempfile.gettempdir', return_value=temporary), \
						patch.dict(os.environ, {
							'FMAN_DEMO_ID': demo_id,
							'FMAN_DATA_DIRECTORY': data_directory,
						}, clear=True):
					with self.assertRaisesRegex(ValueError, 'Refusing to seed'):
						seeder.seed(profile)
			self.assertEqual(list(profile.iterdir()), [])

	def test_seeder_refuses_a_profile_that_links_elsewhere(self):
		# The temp folder may be a link (macOS), but the profile in it may not.
		seeder = _load_seeder()
		with tempfile.TemporaryDirectory() as temporary:
			elsewhere = Path(temporary) / 'elsewhere'
			elsewhere.mkdir()
			profile = Path(temporary) / 'fman-demo-profile'
			profile.symlink_to(elsewhere, target_is_directory=True)
			with patch('tempfile.gettempdir', return_value=temporary), \
					patch.dict(os.environ, {
						'FMAN_DEMO_ID': str(DEMO_ID),
						'FMAN_DATA_DIRECTORY': str(profile),
					}, clear=True):
				with self.assertRaisesRegex(ValueError, 'Refusing to seed'):
					seeder.seed(profile)
			self.assertEqual(list(elsewhere.iterdir()), [])

	def test_reseeding_restores_the_original_fixture_versions(self):
		with tempfile.TemporaryDirectory() as temporary:
			profile = self._profile(temporary)
			self._seed(profile)
			manifest_path = profile / 'Local' / 'PluginUpdateFixtures' / 'manifest.json'
			data = json.loads(manifest_path.read_text(encoding='utf-8'))
			data['plugins'][0]['latest_version'] = 'v3.0.0'
			manifest_path.write_text(json.dumps(data), encoding='utf-8')
			self._seed(profile)
			restored = json.loads(manifest_path.read_text(encoding='utf-8'))
			outdated = next(
				item for item in restored['plugins']
				if item['name'] == 'FmanOutdatedPluginFixture'
			)
			self.assertEqual(outdated['latest_version'], 'v2.0.0')

	def test_fixture_catalog_and_real_picker_hints_need_no_network(self):
		from core import plugin_list
		from core import ui_catalog_fixtures
		from core.commands.plugins import InstallPlugin

		with tempfile.TemporaryDirectory() as temporary:
			profile = self._profile(temporary)
			self._seed(profile)
			manifest = profile / 'Local' / 'PluginUpdateFixtures' / 'manifest.json'
			with patch.dict(os.environ, {
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': str(manifest),
				'FMAN_DATA_DIRECTORY': str(profile),
			}, clear=True), \
				patch.object(plugin_list, 'FMAN_VERSION', 'test-version'), \
				patch('requests.Session.request',
					side_effect=AssertionError('network lookup')):
				catalog = ui_catalog_fixtures.search_fixtures('', 20)
				self.assertEqual({plugin.name for plugin in catalog}, {
					'FmanOutdatedPluginFixture', 'FmanCurrentPluginFixture',
				})
				command = InstallPlugin(None)
				command._installed = {
					status.name: status for status in
						__import__('core.plugin_updates', fromlist=['check_installed'])
						.check_installed([
							str(profile / 'Plugins' / 'Third-party' / name)
							for name in (
								'FmanOutdatedPluginFixture',
								'FmanCurrentPluginFixture',
							)
						])
				}
				command._load_plugin_repos()
				items = list(command._get_matching_repos(''))
				self.assertEqual(len(items), 2)
				hints = {item.title: item.hint for item in items}
				self.assertIn('v1.0.0', hints['FmanOutdatedPluginFixture'])
				self.assertIn('v2.0.0', hints['FmanOutdatedPluginFixture'])
				self.assertIn('v2.0.0', hints['FmanCurrentPluginFixture'])
				self.assertEqual(
					ui_catalog_fixtures.fixture_releases(
						'FmanOutdatedPluginFixture'),
					(
						ui_catalog_fixtures.CatalogReleaseInfo('v2.0.0'),
						ui_catalog_fixtures.CatalogReleaseInfo('v3.0.0'),
					),
				)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_demo_config_and_script_register_all_four_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[DEMO_ID]
		self.assertEqual(demo.name, DEMO_NAME)
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'Screenshot'], list(STILLS),
		)
		config = json.loads(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'fman.json')
			.read_text(encoding='utf-8')
		)
		entries = [entry for entry in config['demos'] if entry['id'] == DEMO_ID]
		self.assertEqual(len(entries), 1)
		self.assertEqual(entries[0]['name'], DEMO_NAME)
		self.assertEqual(entries[0]['formats'], [])
		self.assertEqual((entries[0]['width'], entries[0]['height']), (1920, 1080))
		self.assertNotIn('group', entries[0])
		self.assertIn(
			'Check for plugin updates',
			[step.line for step in demo.steps
			 if step.__class__.__name__ == 'Command'],
		)

	def _observe_dialog(self, window, name, inspect):
		"""Run `inspect` on the next open dialog; return its result or error."""
		observed = []
		attempts = [0]
		def poll():
			dialog = window.get_open_dialog()
			if dialog is None:
				attempts[0] += 1
				if attempts[0] < 500:
					QTimer.singleShot(10, poll)
				else:
					observed.append(TimeoutError(name + ' did not open'))
				return
			try:
				observed.append(inspect(dialog))
			except Exception as error:
				observed.append(error)
				dialog = window.get_open_dialog()
				if dialog is not None:
					dialog.reject()
		QTimer.singleShot(0, poll)
		return observed

	def test_real_picker_and_update_prompt_are_shown_and_declined(self):
		from core import plugin_list
		from core import plugin_updates
		from core.commands import plugin_updates as commands
		from core.commands.plugins import InstallPlugin
		import fman

		with tempfile.TemporaryDirectory() as temporary:
			profile = self._profile(temporary)
			self._seed(profile)
			manifest = profile / 'Local' / 'PluginUpdateFixtures' / 'manifest.json'
			window = MainWindow(self.app, [], None, None, None, None)
			window._theme = type(
				'TestTheme', (), {'get_quicksearch_item_css': lambda self: {
					'padding-top_px': 4, 'padding-left_px': 8,
					'padding-right_px': 8, 'border-top-width_px': 0,
					'border-bottom-width_px': 0,
					'title': {'font-size_pts': 10, 'color': QColor('#ffffff'),
						'highlight': {'color': QColor('#ffffff'), 'bold': False}},
					'hint': {'font-size_pts': 8, 'color': QColor('#ffffff')},
					'description': {'font-size_pts': 8,
						'color': QColor('#ffffff')},
				}}
			)()
			window.resize(1000, 700)
			window.show()
			self.addCleanup(window.close)
			self.addCleanup(self.app.processEvents)
			def inspect_picker(dialog):
				items = dialog.findChild(QListView)
				self.assertIsNotNone(items)
				entries = [items.model().index(row, 0).data(UserRole)
					for row in range(items.model().rowCount())]
				by_name = {item.title: item.hint for item in entries}
				self.assertIn('FmanOutdatedPluginFixture', by_name)
				self.assertIn('v1.0.0', by_name['FmanOutdatedPluginFixture'])
				self.assertIn('v2.0.0', by_name['FmanOutdatedPluginFixture'])
				self.assertIn('update available',
					by_name['FmanOutdatedPluginFixture'])
				self.assertIn('FmanCurrentPluginFixture', by_name)
				self.assertIn('v2.0.0', by_name['FmanCurrentPluginFixture'])
				dialog.reject()
				return True
			command = InstallPlugin(window)
			plugin_dirs = [
				str(profile / 'Plugins' / 'Third-party' / name)
				for name in (
					'FmanOutdatedPluginFixture', 'FmanCurrentPluginFixture',
				)
			]
			with patch.dict(os.environ, {
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': str(manifest),
				'FMAN_DATA_DIRECTORY': str(profile),
			}, clear=True), \
				patch.object(plugin_list, 'FMAN_VERSION', 'test-version'), \
				patch('requests.Session.request',
					side_effect=AssertionError('network lookup')):
				command._load_plugin_repos()
				command._installed = {
					status.name: status for status in
					plugin_updates.check_installed(plugin_dirs)
				}
				observed_picker = self._observe_dialog(
					window, 'plugin picker', inspect_picker)
				window.show_quicksearch(command._get_matching_repos)
				self.assertEqual(observed_picker, [True])

			def inspect_prompt(dialog):
				text = '\n'.join(label.text()
					for label in dialog.findChildren(QLabel))
				self.assertIn('FmanOutdatedPluginFixture', text)
				self.assertIn('v1.0.0', text)
				self.assertIn('v2.0.0', text)
				self.assertIn('Update 1 plugin(s) now?', text)
				button = dialog.button(commands.NO)
				self.assertIsNotNone(button)
				button.click()
				return text
			# A real QMessageBox window aborts under Qt's offscreen platform.
			with patch.dict(os.environ, {
				'FMAN_UI_PLUGIN_UPDATE_FIXTURES': '1',
				'FMAN_UI_PLUGIN_UPDATE_MANIFEST': str(manifest),
				'FMAN_DATA_DIRECTORY': str(profile),
			}, clear=True), \
				patch.object(plugin_list, 'FMAN_VERSION', 'test-version'), \
				patch.object(commands, '_get_thirdparty_plugins', return_value=[
					plugin_dirs[0], plugin_dirs[1],
				]), \
				patch.object(commands, 'load_json', return_value={}), \
				patch.object(commands, 'save_json'), \
				patch.object(fman, '_get_app_ctxt',
					return_value=type('Context', (), {'main_window': window})()), \
				patch.object(MessageBox, 'show', lambda box: None), \
				patch('requests.Session.request',
					side_effect=AssertionError('network lookup')):
				observed_prompt = self._observe_dialog(
					window, 'update prompt', inspect_prompt)
				commands.CheckForPluginUpdates(None)()
			self.assertEqual(len(observed_prompt), 1)
			self.assertIsInstance(observed_prompt[0], str, observed_prompt[0])


if __name__ == '__main__':
	unittest.main()
