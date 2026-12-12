import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QListWidget

from fman.impl.scripting.automation import AutomationActions
from fman.impl.widgets import MainWindow
from fman.url import as_os_path


PROJECT_ROOT = Path(__file__).resolve().parents[5]
CORE_PATH = (
	PROJECT_ROOT / 'src' / 'main' / 'resources' / 'base' / 'Plugins' / 'Core'
)
if str(CORE_PATH) not in sys.path:
	sys.path.insert(0, str(CORE_PATH))
DEMO_ID = 56
DEMO_NAME = 'visual-plugin-binding-conflicts'
STILLS = [
	'plugin-binding-conflicts-checked-dark',
	'plugin-binding-conflicts-space-unticked-dark',
	'plugin-binding-conflicts-cancelled-dark',
	'plugin-binding-conflicts-checked-light',
	'plugin-binding-conflicts-space-unticked-light',
	'plugin-binding-conflicts-cancelled-light',
]
FIXTURE_PATH = (
	PROJECT_ROOT / 'tools' / 'create_media' / 'DemoBindingConflicts'
	/ 'demo_binding_conflicts' / '__init__.py'
)


def _load_fixture():
	spec = importlib.util.spec_from_file_location(
		'demo_binding_conflicts', FIXTURE_PATH,
	)
	module = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(module)
	return module


class PluginBindingConflictsDemoTest(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_demo_is_registered_with_six_qt_stills_and_isolated_states(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[DEMO_ID]
		self.assertEqual(demo.name, DEMO_NAME)
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'Screenshot'], STILLS,
		)
		for suffix in ('dark', 'light'):
			checked = STILLS.index(f'plugin-binding-conflicts-checked-{suffix}')
			unticked = STILLS.index(
				f'plugin-binding-conflicts-space-unticked-{suffix}')
			cancelled = STILLS.index(
				f'plugin-binding-conflicts-cancelled-{suffix}')
			self.assertLess(checked, unticked)
			self.assertLess(unticked, cancelled)
			self.assertIn(STILLS[cancelled], [
				step.name for step in demo.steps
				if step.__class__.__name__ == 'Screenshot'
			])
			self.assertEqual(demo.steps[
				next(i for i, step in enumerate(demo.steps)
					if getattr(step, 'name', None) == STILLS[checked]) - 1
			].__class__.__name__, 'Pause')
			self.assertIn('Escape', [
				getattr(step, 'chord', '') for step in demo.steps
			])

		config = json.loads(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'fman.json')
			.read_text(encoding='utf-8')
		)
		entries = [item for item in config['demos'] if item['id'] == DEMO_ID]
		self.assertEqual(len(entries), 1)
		entry = entries[0]
		self.assertEqual(entry['name'], DEMO_NAME)
		self.assertEqual(entry['formats'], [])
		self.assertEqual((entry['width'], entry['height'], entry['fps']),
			(1920, 1080, 2))
		self.assertIsNone(entry.get('group'))
		self.assertEqual(len(config['demos']), len({
			item['id'] for item in config['demos']
		}))

	def test_demo_fixture_is_copied_only_for_its_id_and_copy_failure_aborts(self):
		launcher = (
			PROJECT_ROOT / 'tools' / 'create_media' / 'run_fman_demo.bat'
		).read_text(encoding='utf-8')
		self.assertIn('if "%1"=="56"', launcher)
		self.assertIn('DemoBindingConflicts', launcher)
		self.assertIn('FMAN_DEMO_PROFILE=%FMAN_DATA_DIRECTORY%', launcher)
		self.assertNotIn('BindingConflictSample', launcher)
		self.assertRegex(launcher, r'if errorlevel 1 exit /b 1')
		self.assertTrue(FIXTURE_PATH.is_file())

		fixture = _load_fixture()
		self.assertEqual(fixture.DEMO_ID, DEMO_ID)
		self.assertEqual(fixture.SAMPLE_PLUGIN_NAME,
			'binding_conflict_sample')
		self.assertFalse((
			PROJECT_ROOT / 'tools' / 'create_media' / 'DemoBindingConflicts'
			/ 'Key Bindings.json'
		).exists())

	def test_fixture_profile_guard_requires_demo_56_before_profile_access(self):
		fixture = _load_fixture()
		with patch.dict('os.environ', {
			'FMAN_DEMO_ID': '55',
			'FMAN_DATA_DIRECTORY': str(PROJECT_ROOT / 'real-profile'),
		}, clear=True):
			with self.assertRaises(RuntimeError):
				fixture.require_isolated_demo_profile()
		with patch.object(fixture, 'DATA_DIRECTORY', str(PROJECT_ROOT)), \
			patch.dict('os.environ', {
				'FMAN_DEMO_ID': str(DEMO_ID),
				'FMAN_DEMO_PROFILE': str(PROJECT_ROOT),
				'FMAN_DEMO_REPO_ROOT': str(PROJECT_ROOT),
			}, clear=True):
			with self.assertRaises(RuntimeError):
				fixture.require_isolated_demo_profile()

	def test_archive_is_built_from_local_sample_plugin_files(self):
		fixture = _load_fixture()
		import io
		import zipfile
		with tempfile.TemporaryDirectory() as temp_root:
			profile = str(Path(temp_root) / 'fman-demo-profile')
			Path(profile).mkdir()
			with patch.object(fixture, 'DATA_DIRECTORY', profile), \
				patch.dict('os.environ', {
					'FMAN_DEMO_ID': str(DEMO_ID),
					'FMAN_DEMO_REPO_ROOT': str(PROJECT_ROOT),
					'FMAN_DEMO_PROFILE': profile,
				}, clear=True):
				archive = fixture.build_sample_plugin_archive()
		with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
			self.assertEqual(set(zipped.namelist()), {
				'__init__.py', 'Key Bindings.json',
			})
			bindings = json.loads(zipped.read('Key Bindings.json'))
		self.assertEqual([binding['keys'][0] for binding in bindings],
			['Space', 'F1'])
		self.assertEqual(
			[binding['command'] for binding in bindings],
			[
				'binding_conflict_sample_action',
				'binding_conflict_sample_help',
			],
		)
		self.assertTrue(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'BindingConflictSample'
			 / 'binding_conflict_sample' / '__init__.py').is_file()
		)

	def test_install_command_uses_production_install_and_load_functions(self):
		fixture = _load_fixture()
		source = FIXTURE_PATH.read_text(encoding='utf-8')
		self.assertIn('install_zip(', source)
		self.assertIn('load_installed_plugin(', source)
		self.assertNotIn('PluginBindingConflictDialog(', source)
		self.assertNotIn('find_conflicts(', source)
		self.assertIn('DemoInstallBindingConflictSample', dir(fixture))
		self.assertNotIn('requests.', source)
		self.assertNotIn('urllib.request', source)

	def test_real_review_dialog_cancels_and_removes_extracted_sample(self):
		fixture = _load_fixture()
		from core import plugin_binding_conflicts, plugin_installation

		with tempfile.TemporaryDirectory() as temp_root, \
				tempfile.TemporaryDirectory() as thirdparty:
			profile = str(Path(temp_root) / 'fman-demo-profile')
			Path(profile).mkdir()
			unrelated_plugin = Path(profile) / 'Plugins' / 'User' / 'Unrelated'
			unrelated_plugin.mkdir(parents=True)
			unrelated_file = unrelated_plugin / 'keep.txt'
			unrelated_file.write_text('leave intact', encoding='utf-8')
			def extract_archive(source_url, destination_url):
				archive_path = source_url.removeprefix('zip://')
				destination = as_os_path(destination_url)
				Path(destination).mkdir(parents=True, exist_ok=True)
				with ZipFile(archive_path) as archive:
					archive.extractall(destination)
			def remove_directory(url):
				shutil.rmtree(as_os_path(url))
			with patch.object(fixture, 'DATA_DIRECTORY', profile), \
				patch.dict('os.environ', {
					'FMAN_DEMO_ID': str(DEMO_ID),
					'FMAN_DEMO_REPO_ROOT': str(PROJECT_ROOT),
					'FMAN_DEMO_PROFILE': profile,
				}, clear=True), \
				patch.object(plugin_installation,
					'_THIRDPARTY_PLUGINS_DIR', thirdparty), \
				patch.object(plugin_installation, 'exists', return_value=False), \
				patch.object(plugin_installation, 'iterdir', return_value=[]), \
				patch.object(plugin_installation, 'is_dir', return_value=False), \
				patch.object(plugin_installation, 'copy',
					side_effect=extract_archive), \
				patch.object(plugin_installation, 'delete',
					side_effect=remove_directory), \
				patch.object(plugin_binding_conflicts, 'load_json', return_value=[
					{'keys': ['Space'], 'command': 'toggle_selection'},
					{'keys': ['F1'], 'command': 'show_help'},
				]), \
				patch.object(plugin_binding_conflicts,
					'load_user_bindings', return_value=[]), \
				patch.object(plugin_binding_conflicts,
					'save_user_bindings') as save_user_bindings, \
				patch.object(plugin_installation, 'load_plugin') as load_plugin, \
				patch.object(plugin_installation, 'unload_plugin'):
				self.assertFalse(Path(thirdparty,
					fixture.SAMPLE_PLUGIN_NAME).exists())
				window = MainWindow(self.app, [], None, None, None, None)
				window.resize(600, 400)
				window.show()
				self.addCleanup(window.close)
				self.addCleanup(self.app.processEvents)
				observed = []
				def interact_with_modal_dialog():
					dialog = self.app.activeModalWidget()
					if dialog is None:
						QTimer.singleShot(10, interact_with_modal_dialog)
						return
					try:
						items = dialog.findChild(QListWidget)
						self.assertIsNotNone(items)
						self.assertEqual(items.count(), 2)
						self.assertEqual(items.item(0).text(),
							'Space: toggle_selection → '
							'binding_conflict_sample_action')
						self.assertEqual(items.item(1).text(),
							'F1: show_help → binding_conflict_sample_help')
						self.assertEqual(
							[items.item(i).checkState() for i in range(2)],
							[Qt.Checked, Qt.Checked],
						)
						png = AutomationActions(window, None).screenshot_png()
						image = QImage.fromData(png, 'PNG')
						self.assertFalse(image.isNull())
						self.assertEqual(image.width(), dialog.width())
						items.setFocus()
						QTest.keyClick(items, Qt.Key_Home)
						QTest.keyClick(items, Qt.Key_Space)
						self.assertEqual(
							[items.item(i).checkState() for i in range(2)],
							[Qt.Unchecked, Qt.Checked],
						)
						QTest.keyClick(dialog, Qt.Key_Escape)
						observed.append(True)
					except Exception as error:
						observed.append(error)
						dialog = self.app.activeModalWidget()
						if dialog is not None:
							dialog.reject()

				command = fixture.DemoInstallBindingConflictSample(window)
				QTimer.singleShot(0, interact_with_modal_dialog)
				QTimer.singleShot(5000, lambda: (
					self.app.activeModalWidget() is not None
					and self.app.activeModalWidget().reject()
				))
				self.assertFalse(command())
				self.assertEqual(observed, [True])
				self.assertFalse(Path(thirdparty,
					fixture.SAMPLE_PLUGIN_NAME).exists())
				load_plugin.assert_not_called()
				save_user_bindings.assert_not_called()
				self.assertEqual(
					unrelated_file.read_text(encoding='utf-8'), 'leave intact',
				)

	def test_failed_install_removes_the_partially_copied_sample(self):
		def copy_then_fail(_source_url, destination_url):
			Path(as_os_path(destination_url)).mkdir()
			raise OSError('copy failed')
		with self._sample_destination() as (command, destination), \
				patch('core.plugin_installation.copy',
					side_effect=copy_then_fail):
			with self.assertRaisesRegex(OSError, 'copy failed'):
				command()
			self.assertFalse(destination.exists())

	def test_existing_destination_is_never_removed(self):
		with self._sample_destination() as (command, destination):
			destination.mkdir()
			with self.assertRaisesRegex(RuntimeError, 'already exists'):
				command()
			self.assertTrue(destination.is_dir())

	@contextmanager
	def _sample_destination(self):
		fixture = _load_fixture()
		from core import plugin_installation
		with tempfile.TemporaryDirectory() as thirdparty, \
				patch.object(fixture, 'require_isolated_demo_profile',
					return_value=PROJECT_ROOT), \
				patch.object(plugin_installation,
					'_THIRDPARTY_PLUGINS_DIR', thirdparty), \
				patch.object(plugin_installation, 'exists', return_value=False), \
				patch.object(plugin_installation, 'iterdir', return_value=[]), \
				patch.object(plugin_installation, 'unload_plugin'), \
				patch.object(plugin_installation, 'delete',
					side_effect=lambda url: shutil.rmtree(as_os_path(url))):
			yield (
				fixture.DemoInstallBindingConflictSample(None),
				Path(thirdparty) / fixture.SAMPLE_PLUGIN_NAME,
			)


if __name__ == '__main__':
	unittest.main()
