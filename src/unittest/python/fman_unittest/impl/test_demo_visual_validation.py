import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path


CONNECTOR_AVAILABLE = (
	importlib.util.find_spec('automated_screenshot_connector') is not None
)


class DemoVisualValidationTest(unittest.TestCase):
	def setUp(self):
		self.project_root = Path(__file__).resolve().parents[5]

	def _input_sequence(self, demo):
		return [
			(step.__class__.__name__, getattr(step, 'chord', None),
			 getattr(step, 'text', None), getattr(step, 'name', None))
			for step in demo.steps
			if step.__class__.__name__ in ('PressKey', 'TypeText', 'Screenshot')
		]

	def _registered_demo(self, demo_id):
		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		return next(item for item in config['demos'] if item['id'] == demo_id)

	def test_shell_folders_demo_captures_palette_goto_and_alert(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[52]
		self.assertEqual(demo.name, 'visual-shell-folders')
		self.assertEqual(self._input_sequence(demo), [
			('PressKey', 'Ctrl+Shift+P', None, None),
			('TypeText', None, 'autostart', None),
			('Screenshot', None, None, 'shell-folders-palette-autostart'),
			('PressKey', 'Escape', None, None),
			('PressKey', 'Ctrl+P', None, None),
			('PressKey', 'Ctrl+A', None, None),
			('TypeText', None, 'shell:startup', None),
			('PressKey', 'Return', None, None),
			('Screenshot', None, None, 'shell-folders-goto-startup'),
			('PressKey', 'Ctrl+P', None, None),
			('PressKey', 'Ctrl+A', None, None),
			('TypeText', None, 'shell:RecycleBinFolder', None),
			('PressKey', 'Return', None, None),
			('Screenshot', None, None, 'shell-folders-recycle-bin-alert'),
			('PressKey', 'Return', None, None),
		])
		registered_demo = self._registered_demo(52)
		self.assertEqual(registered_demo['name'], demo.name)
		self.assertEqual(registered_demo['formats'], [])

	def test_quicksearch_handoff_demo_captures_each_palette_transition(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[51]
		self.assertEqual(demo.name, 'visual-quicksearch-handoff')
		self.assertEqual(self._input_sequence(demo), [
			('PressKey', 'Ctrl+P', None, None),
			('Screenshot', None, None, 'quicksearch-goto-before-file-mention'),
			('TypeText', None, '@', None),
			('Screenshot', None, None, 'quicksearch-file-mention'),
			('PressKey', 'Backspace', None, None),
			('Screenshot', None, None, 'quicksearch-goto-after-backspace'),
			('TypeText', None, '>', None),
			('Screenshot', None, None, 'quicksearch-command-palette'),
		])

		registered_demo = self._registered_demo(51)
		self.assertEqual(registered_demo['name'], demo.name)
		self.assertEqual(registered_demo['formats'], [])

	def test_cursor_focus_demo_captures_panes_popups_and_background_by_theme(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[50]
		self.assertEqual(demo.name, 'visual-cursor-focus')
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'ScreenStill'],
			[
				f'cursor-{state}-{theme.lower().replace(" ", "-")}'
				for theme in ('Light', 'Dark', 'High Contrast')
				for state in ('pane-focus', 'popup-focus', 'background')
			],
		)
		keys = [step.chord for step in demo.steps
			if step.__class__.__name__ == 'PressKey']
		self.assertTrue(any(
			keys[index:index + 3] == ['Home', 'Tab', 'Home']
			for index in range(len(keys) - 2)
		))
		self.assertIn(
			'RaiseExplorerWindow',
			[step.__class__.__name__ for step in demo.steps],
		)
		self.assertEqual(
			[step.title_part for step in demo.steps
			 if step.__class__.__name__ == 'RaiseExplorerWindow'],
			['visual-cursor-focus'] * 3,
		)
		self.assertEqual(
			sum(step.__class__.__name__ == 'OpenExplorerWindow'
				for step in demo.steps),
			3,
		)
		commands = [step.line for step in demo.steps
			if step.__class__.__name__ == 'Command']
		for theme in ('Light', 'Dark', 'High Contrast'):
			self.assertEqual(commands.count(theme), 1)
		steps = [step.__class__.__name__ for step in demo.steps]
		for theme in ('Light', 'Dark', 'High Contrast'):
			still = f'cursor-popup-focus-{theme.lower().replace(" ", "-")}'
			still_index = next(
				index for index, step in enumerate(demo.steps)
				if getattr(step, 'name', None) == still
			)
			self.assertEqual(steps[still_index - 2:still_index],
				['TypeText', 'Pause'])
			self.assertEqual(steps[still_index + 1], 'Pause')
			background = f'cursor-background-{theme.lower().replace(" ", "-")}'
			background_index = next(
				index for index, step in enumerate(demo.steps)
				if getattr(step, 'name', None) == background
			)
			self.assertEqual(
				[(step.__class__.__name__, getattr(step, 'chord', None))
				 for step in demo.steps[background_index + 1:background_index + 3]],
				[('Pause', None), ('CloseNativeDialogs', None)],
			)
			self.assertEqual(
				demo.steps[background_index - 2].__class__.__name__,
				'RaiseExplorerWindow',
			)
			self.assertEqual(
				demo.steps[background_index - 4].__class__.__name__,
				'OpenExplorerWindow',
			)
			self.assertEqual(
				demo.steps[background_index + 3].__class__.__name__,
				'Pause',
			)
		self.assertEqual(
			sum(step.__class__.__name__ == 'TypeText'
				for step in demo.steps), 3,
		)

		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		registered_demo = next(
			item for item in config['demos'] if item['id'] == 50
		)
		self.assertEqual(registered_demo['name'], demo.name)
		self.assertEqual(registered_demo['formats'], [])

	def test_set_text_editor_demo_registered_for_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[49]
		self.assertEqual(demo.name, 'visual-set-text-editor')
		self.assertIn(
			'Set text editor',
			[step.line for step in demo.steps
			 if step.__class__.__name__ == 'Command'],
		)
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'ScreenStill'],
			['set-text-editor-choices'],
		)
		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		registered_demo = next(
			item for item in config['demos'] if item['id'] == 49
		)
		self.assertEqual(registered_demo['name'], demo.name)
		self.assertEqual(registered_demo['formats'], [])

	def test_plugin_info_demo_is_registered_for_short_and_long_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[48]
		self.assertEqual(demo.name, 'visual-plugin-info-dialog')
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'ScreenStill'],
			['plugin-info-short', 'plugin-info-long'],
		)
		opens = [step for step in demo.steps
			 if step.__class__.__name__ == 'OpenPluginInfoDialog']
		self.assertEqual(len(opens), 2)
		self.assertLess(len(opens[0].markdown), len(opens[1].markdown))
		self.assertEqual(
			sum(step.__class__.__name__ == 'ClosePluginInfoDialog'
				for step in demo.steps),
			2,
		)
		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		registered_demo = next(
			item for item in config['demos'] if item['id'] == 48
		)
		self.assertEqual(registered_demo['name'], demo.name)
		self.assertEqual(registered_demo['formats'], [])

	def test_mega_reproduction_demo_is_registered_for_stills(self):
		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		registered_demo = next(
			demo for demo in config['demos'] if demo['id'] == 47
		)
		self.assertEqual(
			registered_demo['name'], 'visual-mega-folder-navigation',
		)
		self.assertEqual(registered_demo['formats'], [])

		launcher = (
			self.project_root / 'tools' / 'create_media'
			/ 'run_fman_demo.bat'
		).read_text()
		self.assertIn('if "%1"=="47"', launcher)
		self.assertIn(
			'LAUNCH_LEFT=C:\\Users\\XIDA\\Documents\\MEGA', launcher,
		)

	def test_compact_delete_demo_is_registered_for_stills(self):
		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		registered_demo = next(
			demo for demo in config['demos'] if demo['id'] == 46
		)
		self.assertEqual(
			registered_demo['name'], 'visual-compact-delete-command',
		)
		self.assertEqual(registered_demo['formats'], [])

	def test_archive_progress_fixture_contains_the_existing_large_sample(self):
		helper_path = (
			self.project_root / 'tools' / 'create_media'
			/ 'seed_archive_progress_demo.py'
		)
		spec = importlib.util.spec_from_file_location(
			'seed_archive_progress_demo', helper_path,
		)
		helper = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(helper)

		with tempfile.TemporaryDirectory() as left_folder:
			left = Path(left_folder)
			helper.seed(left)
			archive_path = left / helper.ARCHIVE_NAME
			with zipfile.ZipFile(archive_path) as archive:
				entries = archive.namelist()
				self.assertEqual(len(entries), helper.FILE_COUNT + 2)
				self.assertIn(f'{helper.ARCHIVE_DIRECTORY}/', entries)
				self.assertIn(helper.SAMPLE_ENTRY, entries)
				self.assertEqual(
					archive.read(
						f'{helper.ARCHIVE_DIRECTORY}/file_00000.bin'
					),
					b'x' * helper.FILE_SIZE,
				)
				sample_path = (
					self.project_root / 'examples' / 'left_pane' / 'dummy.mp4'
				)
				with sample_path.open('rb') as sample:
					self.assertEqual(
						archive.read(helper.SAMPLE_ENTRY), sample.read(),
					)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_visual_validation_demos_take_named_stills(self):
		from fman.impl.demo_scripts import DEMOS

		goto_demo = DEMOS[38]
		archive_demo = DEMOS[39]
		settings_demo = DEMOS[40]
		environment_demo = DEMOS[41]
		unsupported_command_demo = DEMOS[42]
		mapped_drive_demo = DEMOS[43]
		shift_backtrack_demo = DEMOS[44]
		mtp_browser_demo = DEMOS[45]
		compact_delete_demo = DEMOS[46]
		mega_demo = DEMOS[47]
		self.assertEqual(goto_demo.name, 'visual-goto-multiword')
		self.assertEqual(archive_demo.name, 'visual-archive-progress')
		self.assertEqual(
			settings_demo.name, 'visual-settings-save-new-default',
		)
		self.assertEqual(
			environment_demo.name, 'visual-environment-refresh',
		)
		self.assertEqual(
			unsupported_command_demo.name,
			'visual-unsupported-plugin-command',
		)
		self.assertEqual(
			mapped_drive_demo.name, 'visual-open-with-mapped-drive',
		)
		self.assertEqual(
			shift_backtrack_demo.name, 'visual-shift-selection-backtrack',
		)
		self.assertEqual(mtp_browser_demo.name, 'visual-mtp-browser')
		self.assertEqual(
			compact_delete_demo.name, 'visual-compact-delete-command',
		)
		self.assertEqual(mega_demo.name, 'visual-mega-folder-navigation')
		self.assertEqual(
			[step.name for step in mega_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			['mega-sync-root', 'mega-test-folder'],
		)
		self.assertIn(
			'C:\\Users\\XIDA\\Documents\\MEGA\\'
			'fman-19230-mega-visual-validation',
			[step.text for step in mega_demo.steps
			 if step.__class__.__name__ == 'TypeText'],
		)
		mtp_navigation_keys = [
			step.chord for step in mtp_browser_demo.steps
			if step.__class__.__name__ == 'PressKey'
		]
		self.assertEqual(mtp_navigation_keys[:2], ['Tab', 'Home'])
		self.assertEqual(mtp_navigation_keys.count('Down'), 22)
		self.assertEqual(
			[step.chord for step in shift_backtrack_demo.steps
			 if step.__class__.__name__ == 'PressKey'],
			['Home', 'Shift+Down', 'Shift+Down', 'Shift+Up'],
		)
		self.assertEqual(
			[step.name for step in shift_backtrack_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			['shift-selection-backtrack'],
		)
		self.assertEqual(
			[step.name for step in mtp_browser_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			[
				'mtp-device-entry', 'mtp-sample-folder',
				'mtp-sample-file',
			],
		)
		self.assertEqual(
			[step.name for step in compact_delete_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			['delete-command-in-compact-view'],
		)
		self.assertIn(
			'D:\\GIT\\BenjaminKobjolke\\fman\\src\\main\\python'
			'\\fman\\impl',
			[step.text for step in compact_delete_demo.steps
			 if step.__class__.__name__ == 'TypeText'],
		)
		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		registered_demo = next(
			demo for demo in config['demos'] if demo['id'] == 45
		)
		self.assertEqual(
			registered_demo['name'], 'visual-mtp-browser',
		)
		self.assertEqual(registered_demo['formats'], [])
		self.assertEqual(
			[
				step.__class__.__name__ for step in settings_demo.steps
				if step.__class__.__name__ in (
					'AddNewConsoleDefault', 'ShowSavedSettings',
				)
			],
			['AddNewConsoleDefault', 'ShowSavedSettings'],
		)
		self.assertEqual(
			[step.name for step in goto_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			['goto-multiword-suggestion'],
		)
		self.assertEqual(
			[step.name for step in archive_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			['archive-extraction-progress'],
		)
		self.assertEqual(
			[step.name for step in settings_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			[
				'settings-before-save', 'settings-after-save',
				'settings-saved-values',
			],
		)
		self.assertEqual(
			[step.name for step in environment_demo.steps
			 if step.__class__.__name__ == 'ScreenStill'],
			['environment-refresh-before', 'environment-refresh-after'],
		)
		self.assertIn(
			'Unavailable demo command',
			[step.line for step in unsupported_command_demo.steps
			 if step.__class__.__name__ == 'Command'],
		)
		self.assertEqual(
			[step.name for step in unsupported_command_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			['unsupported-command-unavailable'],
		)
		self.assertEqual(
			[step.name for step in mapped_drive_demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			[
				'mapped-drive-path-in-fman', 'mapped-drive-open-with-menu',
				'mapped-drive-app-picker',
			],
		)
		self.assertEqual(
			[step.name for step in mapped_drive_demo.steps
			 if step.__class__.__name__ == 'ScreenStill'],
			['mapped-drive-file-in-explorer'],
		)
		self.assertIn(
			'OpenContextMenu',
			[step.__class__.__name__ for step in mapped_drive_demo.steps],
		)
		self.assertIn(
			'ChooseContextMenuAction',
			[step.__class__.__name__ for step in mapped_drive_demo.steps],
		)
		self.assertIn(
			'RaiseExplorerWindow',
			[step.__class__.__name__ for step in mapped_drive_demo.steps],
		)
		explorer_still = next(
			step for step in mapped_drive_demo.steps
			if getattr(step, 'name', '') == 'mapped-drive-file-in-explorer'
		)
		self.assertTrue(explorer_still.explorer_window)
		self.assertEqual(
			sum(
				step.__class__.__name__ == 'ChangeDemoEnvironmentValue'
				for step in environment_demo.steps
			),
			1,
		)
		self.assertIn(
			'Increase font size',
			[step.line for step in settings_demo.steps
			 if step.__class__.__name__ == 'Command'],
		)
		self.assertEqual(
			sum(
				step.line == 'Increase font size'
				for step in settings_demo.steps
				if step.__class__.__name__ == 'Command'
			),
			4,
		)
		self.assertIn(
			'Ctrl+Shift+P',
			[step.chord for step in settings_demo.steps
			 if step.__class__.__name__ == 'PressKey'],
		)

	def test_environment_refresh_launcher_restores_registry_state(self):
		launcher = (
			self.project_root / 'tools' / 'create_media'
			/ 'run_fman_demo.bat'
		).read_text()
		registry_script = (
			self.project_root / 'tools' / 'create_media'
			/ 'demo_environment_registry.ps1'
		).read_text()
		self.assertIn('if "%1"=="41"', launcher)
		self.assertIn('demo_environment_registry.ps1', launcher)
		self.assertIn('DEMO41_SECOND_FOLDER=%LEFT%\\projects\\beta', launcher)
		self.assertIn('RegistryValueKind', registry_script)
		self.assertIn('GetValueKind', registry_script)
		self.assertIn('DoNotExpandEnvironmentNames', registry_script)
		self.assertIn('DeleteValue', registry_script)
		self.assertIn('0x001a', registry_script)
		self.assertIn('DEMO41_EXIT', launcher)
		self.assertLess(
			launcher.index('"%FMAN_PYTHON%" src\\main\\python\\fman\\main.py'),
			launcher.rindex('DEMO41_EXIT'),
		)

		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		demo = next(demo for demo in config['demos'] if demo['id'] == 41)
		self.assertEqual(demo['formats'], [])

	def test_mapped_drive_demo_is_registered_and_cleans_up_its_mapping(self):
		launcher = (
			self.project_root / 'tools' / 'create_media'
			/ 'run_fman_demo.bat'
		).read_text()
		config = json.loads(
			(self.project_root / 'tools' / 'create_media' / 'fman.json')
			.read_text()
		)
		demo = next(demo for demo in config['demos'] if demo['id'] == 43)
		self.assertEqual(demo['name'], 'visual-open-with-mapped-drive')
		self.assertEqual(demo['formats'], [])
		self.assertIn('if "%1"=="43"', launcher)
		self.assertIn('DEMO43_DRIVE', launcher)
		self.assertIn('DEMO43_OWN_MAPPING', launcher)
		self.assertIn('$_.DisplayRoot -ieq $env:DEMO43_SHARE', launcher)
		self.assertIn('net use', launcher.lower())
		self.assertIn('mapped-drive-demo.txt', launcher)
		self.assertIn('LAUNCH_LEFT', launcher)
		self.assertIn('file://!DEMO43_LEFT!', launcher)
		self.assertIn('LAUNCH_RIGHT=!LAUNCH_LEFT!', launcher)
		self.assertIn('DEMO43_EXIT', launcher)
		self.assertIn('Apps.json', launcher)
		self.assertLess(
			launcher.index('"%FMAN_PYTHON%" src\\main\\python\\fman\\main.py'),
			launcher.rindex('net use "!DEMO43_DRIVE!" /delete /y'),
		)

	def test_mtp_demo_starts_checks_and_stops_the_virtual_phone(self):
		launcher = (
			self.project_root / 'tools' / 'create_media'
			/ 'run_fman_demo.bat'
		).read_text()
		start = launcher.index('if "%1"=="45" (\n\tcall :DEMO45')
		demo = launcher.index('\n:DEMO45\n', start)
		cleanup = launcher.index('\n:DEMO45_CLEANUP\n', demo)
		start_phone = launcher.index('virtual-mtp-device\\start.bat', demo)
		check_phone = launcher.index(
			'virtual-mtp-device\\tools\\check.bat', demo,
		)
		launch_fman = launcher.index(
			'"%FMAN_PYTHON%" src\\main\\python\\fman\\main.py', demo,
		)
		stop_phone = launcher.index('virtual-mtp-device\\stop.bat', launch_fman)
		self.assertLess(start_phone, check_phone)
		self.assertLess(check_phone, launch_fman)
		self.assertLess(launch_fman, stop_phone)
		self.assertEqual(launcher.count('virtual-mtp-device\\stop.bat'), 1)
		self.assertEqual(launcher[demo:cleanup].count('goto DEMO45_CLEANUP'), 2)
		self.assertIn('LAUNCH_LEFT=drives://', launcher[demo:cleanup])
		self.assertIn('LAUNCH_RIGHT=drives://', launcher[demo:cleanup])
		self.assertIn('set "DEMO_EXIT=%ERRORLEVEL%"', launcher)

	@unittest.skipUnless(
		shutil.which('powershell'), 'Windows PowerShell is unavailable',
	)
	def test_environment_refresh_restore_round_trip_and_broadcast(self):
		script = (
			self.project_root / 'tools' / 'create_media'
			/ 'demo_environment_registry.ps1'
		)
		with tempfile.TemporaryDirectory() as temporary_directory:
			test_script = Path(temporary_directory) / 'restore_test.ps1'
			quoted_script = str(script).replace("'", "''")
			test_script.write_text(
				f"""
$ErrorActionPreference = 'Stop'
$key = [pscustomobject]@{{ values = @{{}}; deleted = @(); writes = @() }}
$key | Add-Member ScriptMethod SetValue {{
	param($keyName, $value, $kind)
	$this.values[$keyName] = @($value, $kind)
	$this.writes += ,@($keyName, $value, $kind)
}}
$key | Add-Member ScriptMethod DeleteValue {{
	param($keyName, $throwOnMissing)
	$this.values.Remove($keyName)
	$this.deleted += $keyName
}}
. '{quoted_script}' -Mode Restore -StateFile 'unused' -RegistryKey $key
$broadcasts = 0
$broadcast = {{ $script:broadcasts++ }}
Restore-DemoEnvironmentValue `
	([pscustomobject]@{{ exists = $true; kind = 'DWord'; value = 37 }}) `
	$key 'FMAN_REFRESH_TEST' $broadcast
$saved = $key.values['FMAN_REFRESH_TEST']
if ($saved[0] -ne 37) {{ throw 'Existing registry data was not restored' }}
if ($saved[1] -ne [Microsoft.Win32.RegistryValueKind]::DWord) {{
	throw 'Existing registry kind was not restored'
}}
if ($broadcasts -ne 1) {{ throw 'Existing value restore did not broadcast' }}
Restore-DemoEnvironmentValue `
	([pscustomobject]@{{ exists = $false }}) `
	$key 'FMAN_REFRESH_TEST' $broadcast
if ($key.values.ContainsKey('FMAN_REFRESH_TEST')) {{
	throw 'Previously absent registry value was not deleted'
}}
if ($key.deleted.Count -ne 1) {{ throw 'Absent value was not deleted' }}
if ($broadcasts -ne 2) {{ throw 'Absent value restore did not broadcast' }}
""",
				encoding='utf-8',
			)
			subprocess.run(
				['powershell', '-NoProfile', '-File', str(test_script)],
				check=True, capture_output=True, text=True, timeout=30,
			)


if __name__ == '__main__':
	unittest.main()
