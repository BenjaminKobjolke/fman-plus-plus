import unittest
from unittest.mock import patch

from core.os_ import open_terminal_in_directory
from core.terminals import AUTO, PRESETS, installed_presets, resolve


class InstalledPresetsTest(unittest.TestCase):

	def test_presets_are_filtered_in_preference_order(self):
		available = {'wt.exe', 'powershell.exe', 'cmd.exe'}
		which = lambda exe: exe if exe in available else None
		with patch('core.terminals.which', side_effect=which):
			self.assertEqual(
				[PRESETS[0], PRESETS[2], PRESETS[3]], installed_presets()
			)

	def test_auto_resolves_to_first_installed_preset(self):
		which = lambda exe: exe if exe == 'pwsh.exe' else None
		with patch('core.terminals.which', side_effect=which):
			self.assertEqual(PRESETS[1][2], resolve(AUTO))

	def test_auto_falls_back_to_command_prompt(self):
		with patch('core.terminals.which', return_value=None):
			self.assertEqual(PRESETS[-1][2], resolve(AUTO))

	def test_custom_settings_are_returned_unchanged(self):
		settings = {'args': ['custom.exe'], 'cwd': '{curr_dir}'}
		self.assertIs(settings, resolve(settings))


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
