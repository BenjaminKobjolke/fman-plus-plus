import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import terminals
from core.os_ import open_terminal_in_directory
from core.terminals import AUTO, installed_presets, resolve


def core_presets():
	path = Path(__file__).resolve().parents[2] / 'Terminals (Windows).json'
	with path.open(encoding='utf-8') as file:
		entries = json.load(file)
	return [
		(entry['name'], entry.get('exe'), entry['terminal'])
		for entry in entries
	]


class InstalledPresetsTest(unittest.TestCase):

	# Core ships presets for Windows only (open_terminal_in_directory resolves
	# them only there), so read that file whatever platform the tests run on:
	def setUp(self):
		patcher = patch('core.terminals.PLATFORM', 'Windows')
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_presets_are_filtered_in_preference_order(self):
		presets = core_presets()
		available = {'wt.exe', 'powershell.exe', 'cmd.exe'}
		which = lambda exe: exe if exe in available else None
		with patch('core.terminals.which', side_effect=which):
			self.assertEqual(
				[presets[0], presets[2], presets[3]], installed_presets()
			)

	def test_auto_resolves_to_first_installed_preset(self):
		presets = core_presets()
		which = lambda exe: exe if exe == 'pwsh.exe' else None
		with patch('core.terminals.which', side_effect=which):
			self.assertEqual(presets[1][2], resolve(AUTO))

	def test_auto_falls_back_to_command_prompt(self):
		presets = core_presets()
		with patch('core.terminals.which', return_value=None):
			self.assertEqual(presets[-1][2], resolve(AUTO))

	def test_custom_settings_are_returned_unchanged(self):
		settings = {'args': ['custom.exe'], 'cwd': '{curr_dir}'}
		self.assertIs(settings, resolve(settings))

	def test_installed_filter_checks_bare_and_absolute_executables(self):
		absolute_exe = str(Path(tempfile.gettempdir(), 'terminal.exe').resolve())
		presets = [
			('Always available', None, {'args': ['always.exe']}),
			('Bare executable', 'bare.exe', {'args': ['bare.exe']}),
			('Absolute executable', absolute_exe, {'args': [absolute_exe]}),
		]
		with patch('core.terminals.load_presets', return_value=presets), \
				patch('core.terminals.which', return_value='bare.exe') as which, \
				patch('core.terminals.exists', return_value=True) as exists:
			self.assertEqual(presets, installed_presets())
		which.assert_called_once_with('bare.exe')
		exists.assert_called_once_with(absolute_exe)


class LoadPresetsTest(unittest.TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.addCleanup(self.temp.cleanup)
		self.root = Path(self.temp.name)
		self.core_dir = self.root / 'core'
		self.plugin_dir = self.root / 'plugin'
		self.core_dir.mkdir()
		self.plugin_dir.mkdir()
		self.core_file = self.core_dir / 'Terminals (Windows).json'
		self.plugin_file = self.plugin_dir / 'Terminals (Windows).json'
		self.module_file = self.core_dir / 'core' / 'terminals.py'
		self.module_file.parent.mkdir(parents=True)

	def write_entries(self, path, entries):
		path.write_text(json.dumps(entries), encoding='utf-8')

	def load_from_test_plugins(self, json_name, default=None):
		from fman.impl.plugins.config import Config

		config = Config('Windows')
		config.add_dir(str(self.core_dir))
		config.add_dir(str(self.plugin_dir))
		return config.load_json(json_name, default=default)

	def test_core_entries_are_first_then_plugin_entries_without_duplicates(self):
		core = [
			{
				'name': 'Core Terminal', 'exe': 'core.exe',
				'terminal': {'args': ['core.exe']},
			},
		]
		plugin = [
			{
				'name': 'Plugin Terminal', 'exe': 'plugin.exe',
				'terminal': {'args': ['plugin.exe']},
			},
			core[0],
		]
		self.write_entries(self.core_file, core)
		self.write_entries(self.plugin_file, plugin)
		with patch('core.terminals.__file__', str(self.module_file)), \
				patch('core.terminals.PLATFORM', 'Windows'), \
				patch(
					'core.terminals.load_json',
					side_effect=self.load_from_test_plugins,
				):
			self.assertEqual(
				[('Core Terminal', 'core.exe', {'args': ['core.exe']}),
				 ('Plugin Terminal', 'plugin.exe', {'args': ['plugin.exe']})],
				terminals.load_presets(),
			)

	def test_malformed_entries_are_skipped_with_one_counted_message(self):
		self.write_entries(self.core_file, [
			{'name': 'Good', 'terminal': {'args': ['good.exe']}},
			{'terminal': {'args': ['no-name.exe']}},
			{'name': 'No terminal'},
			{'name': 'Invalid terminal', 'terminal': 'not a dict'},
			'not an object',
		])
		with patch('core.terminals.__file__', str(self.module_file)), \
				patch('core.terminals.PLATFORM', 'Windows'), \
				patch('core.terminals.load_json', return_value=[]), \
				patch('core.terminals.show_status_message') as show_status:
			self.assertEqual(
				[('Good', None, {'args': ['good.exe']})], terminals.load_presets()
			)
		show_status.assert_called_once()
		self.assertIn('4', show_status.call_args.args[0])

	def test_load_error_uses_core_entries_and_shows_status(self):
		core = [{'name': 'Core', 'terminal': {'args': ['core.exe']}}]
		self.write_entries(self.core_file, core)
		with patch('core.terminals.__file__', str(self.module_file)), \
				patch('core.terminals.PLATFORM', 'Windows'), \
				patch(
					'core.terminals.load_json',
					side_effect=ValueError('bad plugin JSON'),
				), \
				patch('core.terminals.show_status_message') as show_status:
			self.assertEqual(
				[('Core', None, {'args': ['core.exe']})], terminals.load_presets()
			)
		show_status.assert_called_once()

	def test_auto_uses_installed_plugin_and_prefers_core(self):
		plugin = ('Plugin', 'plugin.exe', {'args': ['plugin.exe']})
		core = ('Core', 'core.exe', {'args': ['core.exe']})
		with patch('core.terminals.load_presets', return_value=[plugin]), \
				patch('core.terminals.which', return_value='plugin.exe'):
			self.assertEqual(plugin[2], resolve(AUTO))
		with patch('core.terminals.load_presets', return_value=[core, plugin]), \
				patch('core.terminals.which', side_effect=lambda exe: exe):
			self.assertEqual(core[2], resolve(AUTO))

	def test_partial_custom_settings_are_completed_from_auto_preset(self):
		custom = {'new_console': True}
		default = {'args': ['core.exe'], 'new_console': False}
		with patch(
			'core.terminals.installed_presets',
			return_value=[('Core', 'core.exe', default)],
		):
			self.assertEqual(
				{'args': ['core.exe'], 'new_console': True}, resolve(custom)
			)


class OpenTerminalInDirectoryTest(unittest.TestCase):

	@patch('core.os_._run_app_from_setting')
	@patch('core.os_.load_json', return_value={'terminal': AUTO})
	@patch('core.os_.PLATFORM', 'Windows')
	@patch('core.terminals.resolve', return_value={'args': ['wt.exe']})
	def test_auto_setting_is_resolved_before_running(
		self, resolve_terminal, _load_json, run_app,
	):
		open_terminal_in_directory(r'C:\folder')

		resolve_terminal.assert_called_once_with(AUTO)
		run_app.assert_called_once_with({'args': ['wt.exe']}, r'C:\folder')


if __name__ == '__main__':
	unittest.main()
