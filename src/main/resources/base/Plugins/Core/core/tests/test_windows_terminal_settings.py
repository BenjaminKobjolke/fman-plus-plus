import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from fman import PLATFORM

from core.os_ import _run_app_from_setting, open_terminal_in_directory


class WindowsTerminalSettingsTest(unittest.TestCase):
	def test_unc_directories_are_entered_with_pushd(self):
		settings_path = (
			Path(__file__).resolve().parents[2] / 'Core Settings (Windows).json'
		)
		with settings_path.open(encoding='utf-8') as file:
			settings = json.load(file)

		self.assertEqual(settings['terminal'], 'auto')
		terminals_path = (
			Path(__file__).resolve().parents[2] / 'Terminals (Windows).json'
		)
		with terminals_path.open(encoding='utf-8') as file:
			presets = json.load(file)
		command_prompt = next(
			preset['terminal'] for preset in presets
			if preset['name'] == 'Command Prompt'
		)
		self.assertEqual(command_prompt['args'], [
			'C:\\Windows\\System32\\cmd.exe', '/k', 'pushd', '{curr_dir}',
		])
		self.assertTrue(command_prompt['new_console'])
		self.assertNotEqual('{curr_dir}', command_prompt.get('cwd'))

	@unittest.skipUnless(
		PLATFORM == 'Windows', 'CREATE_NEW_CONSOLE only exists on Windows'
	)
	@patch('core.os_.Popen')
	def test_new_console_setting_requests_a_separate_console(self, popen):
		app = {
			'args': ['cmd.exe', '/k', 'pushd', '{curr_dir}'],
			'new_console': True,
		}

		_run_app_from_setting(app, r'\\server\share')

		popen.assert_called_once_with(
			args=['cmd.exe', '/k', 'pushd', r'\\server\share'],
			creationflags=subprocess.CREATE_NEW_CONSOLE,
		)

	@patch('core.os_.PLATFORM', 'Mac')
	@patch('core.os_.Popen')
	def test_new_console_setting_is_ignored_off_windows(self, popen):
		# Popen rejects creationflags outside Windows with ValueError, so a
		# setting copied from a Windows preset must not stop the terminal.
		app = {'args': ['/usr/bin/open', '{curr_dir}'], 'new_console': True}

		_run_app_from_setting(app, '/Users/me')

		popen.assert_called_once_with(args=['/usr/bin/open', '/Users/me'])

	@patch('core.os_.PLATFORM', 'Windows')
	@patch('core.os_._run_app_from_setting')
	@patch('core.os_.load_json', return_value={
		'terminal': {'args': ['cmd.exe', '/k', 'pushd', '{curr_dir}']},
	})
	def test_unc_forward_slashes_are_converted_for_cmd(
		self, _load_json, run_app,
	):
		open_terminal_in_directory('//localhost/D$/fman-demo/35-left')

		run_app.assert_called_once_with(
			{'args': ['cmd.exe', '/k', 'pushd', '{curr_dir}']},
			r'\\localhost\D$\fman-demo\35-left',
		)


if __name__ == '__main__':
	unittest.main()
