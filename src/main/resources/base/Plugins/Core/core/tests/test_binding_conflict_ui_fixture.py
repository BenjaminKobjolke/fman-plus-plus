"""Readout coverage for the real shortcut-conflict checklist."""

from core.plugin_binding_conflict_dialog import PluginBindingConflictDialog
from core.plugin_binding_conflicts import BindingConflict
from core import plugin_binding_conflicts, plugin_installation, user_bindings
from importlib.util import module_from_spec, spec_from_file_location
from fman.impl.scripting.automation import AutomationActions
from core.key_bindings import KEY_BINDINGS_FILE
from PyQt5.QtCore import QEvent, Qt, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
import os
import shutil
import sys


_SUPPORT_PATH = Path(__file__).resolve().parents[8] / 'tools' / 'fman_ui' / \
	'binding_conflict_support_plugin' / 'Binding Conflict Test Support' / \
	'binding_conflict_test_support' / '__init__.py'
_SUPPORT_SPEC = spec_from_file_location('binding_conflict_test_support', _SUPPORT_PATH)
binding_conflict_support = module_from_spec(_SUPPORT_SPEC)
sys.modules[_SUPPORT_SPEC.name] = binding_conflict_support
_SUPPORT_SPEC.loader.exec_module(binding_conflict_support)


class BindingConflictUiFixtureTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def _support_command(self, profile, marker=True):
		(profile / 'Plugins' / 'User' / 'Binding Conflict Test Support' /
			'binding_conflict_test_support').mkdir(parents=True, exist_ok=True)
		archive = (profile / 'Plugins' / 'User' / 'Binding Conflict Test Support' /
			'binding_conflict_test_support' / 'space-conflict-fixture.zip')
		archive.write_bytes(b'local archive')
		settings = profile / 'Local' / 'Settings.json'
		settings.parent.mkdir(parents=True, exist_ok=True)
		settings.write_text(json.dumps({'scripting_api': {'automation': True}}),
			encoding='utf-8')
		if marker:
			os.environ[binding_conflict_support.PROFILE_MARKER] = str(profile)
		else:
			os.environ.pop(binding_conflict_support.PROFILE_MARKER, None)
		self.addCleanup(os.environ.pop, binding_conflict_support.PROFILE_MARKER, None)
		return binding_conflict_support.UiInstallBindingConflictFixture(object())

	def _close_dialog(self, dialog):
		dialog.close()
		dialog.deleteLater()
		self.app.sendPostedEvents(None, QEvent.DeferredDelete)

	def test_readout_reports_visible_copy_buttons_and_actual_item_state(self):
		dialog = PluginBindingConflictDialog('Fixture', [BindingConflict(
			'Space', 'toggle_selection', 'ui_binding_conflict_action')])
		self.addCleanup(self._close_dialog, dialog)
		dialog.show()
		self.app.processEvents()
		window = type('Window', (), {
			'get_open_dialog': lambda _self: dialog,
		})()
		readout = AutomationActions(
			window, None, native_readout=object()).get_dialog()
		self.assertIn('Unticked shortcuts keep their current command:',
			readout['text'])
		self.assertEqual(['OK', 'Cancel'], readout['buttons'])
		self.assertEqual([{
			'text': 'Space: toggle_selection → ui_binding_conflict_action',
			'checked': True, 'current': True,
		}], readout['items'])
		dialog._list.setFocus()
		QTest.keyClick(dialog._list, Qt.Key_Home)
		QTest.keyClick(dialog._list, Qt.Key_Space)
		self.assertFalse(AutomationActions(
			window, None, native_readout=object()).get_dialog()
			['items'][0]['checked'])

	def _review(self, plugin_directory, settings_directory, decision):
		(plugin_directory / 'Key Bindings.json').write_text(json.dumps([{
			'keys': ['Space'], 'command': 'fixture_action',
		}]), encoding='utf-8')
		original_settings = user_bindings._SETTINGS_PLUGIN
		user_bindings._SETTINGS_PLUGIN = str(settings_directory)
		self.addCleanup(setattr, user_bindings, '_SETTINGS_PLUGIN', original_settings)
		with patch.object(plugin_binding_conflicts, 'load_json', return_value=[{
			'keys': ['Space'], 'command': 'toggle_selection',
		}]), patch.object(user_bindings, '_reload_settings_plugin'):
			def choose():
				dialog = QApplication.activeModalWidget()
				if decision == 'refuse':
					dialog._list.setFocus()
					QTest.keyClick(dialog._list, Qt.Key_Home)
					QTest.keyClick(dialog._list, Qt.Key_Space)
				if decision == 'cancel':
					QTest.keyClick(dialog, Qt.Key_Escape)
				else:
					QTest.keyClick(dialog, Qt.Key_Return)
			QTimer.singleShot(0, choose)
			return plugin_binding_conflicts.review_plugin_bindings(
				str(plugin_directory))

	def test_review_uses_production_pin_writer_for_accepted_refusal(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			plugin = root / 'plugin'
			plugin.mkdir()
			settings = root / 'settings'
			self.assertTrue(self._review(plugin, settings, 'refuse'))
			path = Path(user_bindings.user_bindings_path(KEY_BINDINGS_FILE))
			self.assertEqual([{
				'keys': ['Space'], 'command': 'toggle_selection',
			}], json.loads(path.read_text(encoding='utf-8')))

	def test_review_checked_acceptance_does_not_write_a_pin(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			plugin = root / 'plugin'
			plugin.mkdir()
			settings = root / 'settings'
			self.assertTrue(self._review(plugin, settings, 'accept'))
			self.assertFalse(Path(user_bindings.user_bindings_path(
				KEY_BINDINGS_FILE)).exists())

	def test_install_cancel_removes_candidate_before_loading(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			plugin = root / 'candidate'
			plugin.mkdir()
			(plugin / 'Key Bindings.json').write_text(json.dumps([{
				'keys': ['Space'], 'command': 'fixture_action',
			}]), encoding='utf-8')
			settings = root / 'settings'
			original_settings = user_bindings._SETTINGS_PLUGIN
			user_bindings._SETTINGS_PLUGIN = str(settings)
			self.addCleanup(setattr, user_bindings, '_SETTINGS_PLUGIN',
				original_settings)
			with patch.object(plugin_binding_conflicts, 'load_json', return_value=[{
				'keys': ['Space'], 'command': 'toggle_selection',
			}]), patch.object(user_bindings, '_reload_settings_plugin'), \
				patch.object(plugin_installation, '_THIRDPARTY_PLUGINS_DIR',
					str(root)), \
				patch.object(plugin_installation, 'delete',
					side_effect=lambda _url: shutil.rmtree(plugin)), \
				patch.object(plugin_installation, 'unload_plugin',
					side_effect=ValueError), \
				patch.object(plugin_installation, 'load_plugin') as load:
				QTimer.singleShot(0, lambda: QTest.keyClick(
					QApplication.activeModalWidget(), Qt.Key_Escape))
				loaded = plugin_installation.load_installed_plugin(
					str(plugin), type('Window', (), {'get_panes': lambda _self: []})())
		self.assertFalse(loaded)
		self.assertFalse(plugin.exists())
		load.assert_not_called()

	def test_support_command_rejects_missing_marker_before_install(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp).resolve()
			command = self._support_command(profile, marker=False)
			with patch.object(binding_conflict_support, 'DATA_DIRECTORY',
					str(profile)), \
				patch.object(binding_conflict_support, 'install_zip') as install:
				with self.assertRaisesRegex(RuntimeError, 'not enabled'):
					command()
		install.assert_not_called()

	def test_support_command_keeps_accepted_candidate_installed(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp).resolve()
			command = self._support_command(profile)
			candidate = profile / 'Plugins' / 'Third-party' / 'Space Conflict Fixture'
			def install(_name, _archive):
				candidate.mkdir(parents=True)
				return str(candidate)
			with patch.object(binding_conflict_support, 'DATA_DIRECTORY',
					str(profile)), \
				patch.object(binding_conflict_support, 'install_zip',
					side_effect=install), \
				patch.object(binding_conflict_support, 'load_installed_plugin',
					return_value=True) as load:
				command()
			self.assertTrue(candidate.is_dir())
			load.assert_called_once_with(str(candidate), command.window)

	def test_support_command_rejects_disabled_automation_and_existing_candidate(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp).resolve()
			command = self._support_command(profile)
			settings = profile / 'Local' / 'Settings.json'
			settings.write_text(json.dumps({
				'scripting_api': {'automation': False},
			}), encoding='utf-8')
			with patch.object(binding_conflict_support, 'DATA_DIRECTORY',
					str(profile)), \
				patch.object(binding_conflict_support, 'install_zip') as install:
				with self.assertRaisesRegex(RuntimeError, 'Automation must be enabled'):
					command()
			install.assert_not_called()
			settings.write_text(json.dumps({
				'scripting_api': {'automation': True},
			}), encoding='utf-8')
			candidate = profile / 'Plugins' / 'Third-party' / 'Space Conflict Fixture'
			candidate.mkdir(parents=True)
			with patch.object(binding_conflict_support, 'DATA_DIRECTORY',
					str(profile)), \
				patch.object(binding_conflict_support, 'install_zip') as install:
				with self.assertRaisesRegex(RuntimeError, 'already exists'):
					command()
			install.assert_not_called()
