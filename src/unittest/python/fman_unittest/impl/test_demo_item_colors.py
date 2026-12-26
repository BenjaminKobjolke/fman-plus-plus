"""Verify the item-colour demo catalogue, steps and launcher isolation."""

import json
import os
from pathlib import Path
from shutil import copyfile
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from automated_screenshot_connector import Command, Screenshot

from fman.impl.demo import ChooseContextMenuAction, OpenContextMenu
from fman.impl.demo_scripts import get_script


ROOT = Path(__file__).resolve().parents[5]
MEDIA = Path('tools/create_media')
LAUNCHER = MEDIA / 'run_fman_demo.bat'
DEMO_ID = 72
DEMO_NAME = 'visual-item-colors'
CAPTURES = (
	'layout-chooser', 'mixed-selection', 'commands-menu', 'picker', 'labelled',
	'submenu-root', 'submenu-expanded', 'recolored', 'clear-menu',
	'file-cleared', 'all-cleared',
)

# Collect the state inherited by fman without starting the real application.
STAND_IN = '''
import json, os, sys
from pathlib import Path
profile = Path(os.environ['FMAN_DATA_DIRECTORY'])
settings = profile / 'Local/Settings.json'
core = list(profile.glob('Plugins/**/Core Settings*.json'))
Path(os.environ['ITEM_COLOR_TEST_RECORD']).write_text(json.dumps({
	'panes': sys.argv[-2:],
	'profile': str(profile),
	'keyring': os.environ['PYTHON_KEYRING_BACKEND'],
	'settings': json.loads(settings.read_text('utf-8-sig')),
	'core': [json.loads(p.read_text('utf-8-sig')) for p in core],
	'fixtures': {p.name: p.is_dir() for p in Path(sys.argv[-2]).iterdir()},
}), 'utf-8')
'''


class DemoItemColorsTest(TestCase):
	"""Keep the stills-only catalogue and evidence in sync."""

	def test_catalogue_agrees_with_script(self) -> None:
		script = get_script(DEMO_ID, [])
		self.assertIsNotNone(script)
		self.assertEqual((DEMO_ID, DEMO_NAME), (script.id, script.name))
		catalogue = json.loads((ROOT / MEDIA / 'fman.json').read_text('utf-8'))
		entry, = [demo for demo in catalogue['demos'] if demo['id'] == DEMO_ID]
		self.assertEqual({
			'id': DEMO_ID, 'name': DEMO_NAME, 'fps': 2, 'formats': [],
			'width': 1920, 'height': 1080,
		}, entry)

	def test_scenario_repeats_all_stills_and_menu_actions(self) -> None:
		from fman.impl.demo_context_menu import OpenContextMenuSubmenu

		steps = get_script(DEMO_ID, []).steps
		self.assertEqual([
			f'item-colors-{capture}-{theme}'
			for theme in ('dark', 'light') for capture in CAPTURES
		], [step.name for step in steps if isinstance(step, Screenshot)])
		commands = [step.line for step in steps if isinstance(step, Command)]
		self.assertIn('Dark', commands)
		self.assertIn('Windows 11 Light', commands)
		self.assertEqual(2, commands.count('folder/;labelled.txt'))
		self.assertEqual(8, sum(isinstance(step, OpenContextMenu) for step in steps))
		self.assertEqual(['Colour'] * 4, [
			step.text for step in steps if isinstance(step, OpenContextMenuSubmenu)
		])
		actions = ['Set colour...', 'Blue', 'Clear colour', 'Clear colour']
		self.assertEqual(actions * 2, [
			step.text for step in steps if isinstance(step, ChooseContextMenuAction)
		])


@skipUnless(sys.platform == 'win32', 'The recorder launches through a batch file')
class ItemColorsLauncherTest(TestCase):
	"""Run the launcher with a disposable project and a recording stand-in."""

	def setUp(self) -> None:
		temporary = TemporaryDirectory()
		self.addCleanup(temporary.cleanup)
		root = Path(temporary.name).resolve()
		self.project = root / 'project'
		self.temp = root / 'temp'
		self.scratch = root / 'scratch'
		self.record = root / 'record.json'
		self.appdata = root / 'appdata'
		self.settings = self.appdata / 'fman/Local/Settings.json'
		for relative in (
			LAUNCHER, MEDIA / 'demo_Theme_default.css',
			Path('tools/find_build_python.bat'),
		):
			target = self.project / relative
			target.parent.mkdir(parents=True, exist_ok=True)
			copyfile(ROOT / relative, target)
		main = self.project / 'src/main/python/fman/main.py'
		main.parent.mkdir(parents=True)
		main.write_text(STAND_IN, 'utf-8')
		self.untouched = (
			self.temp / 'fman-demo-profile/Plugins/kept.txt',
			self.scratch / '72-left/kept.txt',
			self.project / 'examples/left_pane/kept.txt',
			self.project / 'examples/right_pane/kept.txt',
			self.appdata / 'fman/Plugins/User/Settings/Core Settings.json',
		)
		for path in self.untouched:
			path.parent.mkdir(parents=True, exist_ok=True)
			path.write_text('keep', 'utf-8')
		self.settings.parent.mkdir(parents=True)

	def test_item_colour_fixture_and_settings_are_isolated(self) -> None:
		self._launch(json.dumps({
			'theme': 'Windows 11 Light', 'windows_system_context_menu': True,
			'right_button_selection': True, 'language': 'de',
		}), expected_exit=0)
		state = json.loads(self.record.read_text('utf-8'))
		left, right = map(Path, state['panes'])
		self.assertEqual(left, right)
		self.assertEqual('item-colours', left.name)
		self.assertIn(self.scratch, left.parents)
		self.assertEqual({
			'folder': True, 'labelled.txt': False, 'neutral.txt': False,
		}, state['fixtures'])
		self.assertEqual('Dark', state['settings']['theme'])
		self.assertEqual('en', state['settings']['language'])
		self.assertFalse(state['settings'].get('windows_system_context_menu'))
		self.assertFalse(state['settings'].get('right_button_selection'))
		# A fresh Core profile inherits commands and empty labels from the app.
		self.assertEqual([], state['core'])
		self.assertEqual('keyring.backends.null.Keyring', state['keyring'])

	def test_invalid_copied_settings_fail_before_launch(self) -> None:
		for settings in ('{"theme":', '[{"theme": "Dark"}]'):
			with self.subTest(settings=settings):
				output = self._launch(settings, expected_exit=1)
				self.assertIn('cannot reset Settings.json for demo 72', output)
				self.assertFalse(self.record.exists())

	def _launch(self, settings: str, expected_exit: int) -> str:
		self.settings.write_text(settings, 'utf-8')
		result = run(
			['cmd', '/c', str(self.project / LAUNCHER), str(DEMO_ID),
			 '5000', '1920', '1080'],
			capture_output=True, text=True, errors='replace', timeout=20,
			env=dict(
				os.environ, APPDATA=str(self.appdata), TEMP=str(self.temp),
				FMAN_DEMO_SCRATCH=str(self.scratch), FMAN_PYTHON=sys.executable,
				ITEM_COLOR_TEST_RECORD=str(self.record),
			),
		)
		output = result.stdout + result.stderr
		self.assertEqual(expected_exit, result.returncode, output)
		self.assertEqual(settings, self.settings.read_text('utf-8'))
		for path in self.untouched:
			self.assertEqual('keep', path.read_text('utf-8'))
		self.assertEqual(['fman-demo-profile'], os.listdir(self.temp))
		self.assertEqual(['72-left'], os.listdir(self.scratch))
		return output
