"""How demo 70, the Windows context menu, is registered and launched."""

from pathlib import Path
from shutil import copy, copytree
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

import json
import os
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[5]
CREATE_MEDIA = Path('tools', 'create_media')
LAUNCHER = CREATE_MEDIA / 'run_fman_demo.bat'
DEMO_ID, ORDINARY_DEMO_ID = 70, 13
SETTINGS = {
	'theme': 'Größe', 'windows_system_context_menu': True,
	'right_button_selection': True
}
# Runs instead of fman and writes down how it was started.
FMAN_STAND_IN = '''
import json, os, sys
from pathlib import Path
profile = Path(os.environ['FMAN_DATA_DIRECTORY'])
settings = profile / 'Local' / 'Settings.json'
Path(os.environ['TEST_RECORD']).write_text(json.dumps({
	'args': sys.argv[1:],
	'profile': str(profile),
	'keyring': os.environ['PYTHON_KEYRING_BACKEND'],
	'settings': json.loads(settings.read_text('utf-8'))
		if settings.exists() else None,
	'left': {p.name: p.is_dir() for p in Path(sys.argv[-2]).iterdir()},
	'right': [p.name for p in Path(sys.argv[-1]).iterdir()]
}), 'utf-8')
(profile / 'written by fman.txt').write_text('')
sys.exit(int(os.environ['TEST_EXIT_CODE']))
'''


class RegistryTest(TestCase):
	def test_clip_records_the_eight_states(self):
		from fman.impl.demo_scripts import get_script
		from fman.impl.demo_scripts_system_context_menu import \
			RecordWindowsMenu
		script = get_script(DEMO_ID, [])
		self.assertEqual(
			(DEMO_ID, 'visual-windows-context-menu'), (script.id, script.name)
		)
		step, = [s for s in script.steps if isinstance(s, RecordWindowsMenu)]
		self.assertEqual((
			'windows-menu-off', 'windows-menu-root', 'windows-menu-expanded',
			'windows-menu-nested', 'windows-menu-cancelled',
			'windows-menu-focus-before', 'windows-menu-focus-after',
			'windows-menu-off-again'
		), step.stills)

	def test_recorder_catalogue(self):
		config = (PROJECT_ROOT / CREATE_MEDIA / 'fman.json').read_text('utf-8')
		demo, = [d for d in json.loads(config)['demos'] if d['id'] == DEMO_ID]
		self.assertEqual({
			'id': DEMO_ID, 'name': 'visual-windows-context-menu', 'fps': 2,
			'formats': [], 'width': 1920, 'height': 1080
		}, demo)

	def test_registry_does_not_load_the_windows_code(self):
		# In a new process, because other tests load it.
		result = run([
			sys.executable, '-c',
			'import sys, fman.impl.demo_scripts;'
			'print([m for m in sys.modules'
			' if m.startswith("fman.impl.demo_system_context_menu")])'
		], capture_output=True, text=True, timeout=60, env=dict(
			os.environ, PYTHONPATH=str(PROJECT_ROOT / 'src/main/python')
		))
		self.assertEqual(('[]\n', 0), (result.stdout, result.returncode),
			result.stderr)


@skipUnless(sys.platform == 'win32', 'The launcher is a batch file')
class LauncherTest(TestCase):
	"""Runs the real launcher in a copy of the few files that it needs."""

	def setUp(self):
		directory = TemporaryDirectory()
		self.addCleanup(directory.cleanup)
		root = Path(directory.name).resolve()
		self.project = root / 'project'
		self.temp = root / 'temp'
		self.scratch = root / 'scratch'
		self.record = root / 'record.json'
		self.settings = root / 'appdata/fman/Local/Settings.json'
		(self.project / CREATE_MEDIA).mkdir(parents=True)
		for path in (
			LAUNCHER, CREATE_MEDIA / 'demo_Theme_default.css',
			Path('tools', 'find_build_python.bat')
		):
			copy(PROJECT_ROOT / path, self.project / path)
		copytree(
			PROJECT_ROOT / 'examples/right_pane',
			self.project / 'examples/right_pane'
		)
		(self.project / 'examples/left_pane').mkdir()
		main = self.project / 'src/main/python/fman/main.py'
		main.parent.mkdir(parents=True)
		main.write_text(FMAN_STAND_IN, 'utf-8')
		self.settings.parent.mkdir(parents=True)
		self.settings.write_text(
			json.dumps(SETTINGS, ensure_ascii=False), 'utf-8'
		)
		# What other demos left behind.
		self.others = (
			self.temp / 'fman-demo-profile/Plugins/kept.txt',
			self.scratch / '70-left/kept.txt'
		)
		for path in self.others:
			path.parent.mkdir(parents=True)
			path.write_text('')

	def test_take_is_isolated(self):
		self._launch()
		fman = json.loads(self.record.read_text('utf-8'))
		left, right = map(Path, fman['args'][-2:])
		self.assertEqual([
			'--automation-demo', '70', '--automation-demo-port', '5000',
			'--automation-demo-width', '1920',
			'--automation-demo-height', '1080'
		], fman['args'][:-2])
		self.assertEqual({'theme': 'Größe'}, fman['settings'])
		self.assertEqual('keyring.backends.null.Keyring', fman['keyring'])
		self.assertEqual(self.temp, Path(fman['profile']).parent)
		self.assertEqual(
			(self.scratch, self.scratch), (left.parents[1], right.parents[1])
		)
		files = [name for name, is_dir in fman['left'].items() if not is_dir]
		self.assertGreaterEqual(len(files), 3)
		self.assertLess(len(files), len(fman['left']), 'No folder')
		self.assertEqual([], fman['right'])
		self._check_nothing_changed()

	def test_exit_code_of_fman_is_returned(self):
		self._launch(exit_code=7)
		self._check_nothing_changed()

	def test_profile_without_settings(self):
		self.settings.unlink()
		self._launch()
		self.assertIsNone(json.loads(self.record.read_text())['settings'])

	def test_unusable_settings_stop_the_take(self):
		self.settings.write_text('{"windows_system_context_menu": tr')
		output = self._launch(expect_start=False)
		self.assertIn('ERROR: cannot reset Settings.json for demo 70', output)
		self._check_nothing_changed()

	def test_unusable_scratch_folder_stops_the_take(self):
		self.others = self.others[:1]
		self.scratch = self.settings
		self._launch(expect_start=False)
		self._check_nothing_changed()

	def test_other_demos_keep_the_shared_profile(self):
		self._launch(ORDINARY_DEMO_ID)
		fman = json.loads(self.record.read_text('utf-8'))
		self.assertEqual(
			self.temp / 'fman-demo-profile', Path(fman['profile'])
		)
		self.assertEqual(self.scratch / '13-left', Path(fman['args'][-2]))

	def _launch(self, demo_id=DEMO_ID, exit_code=0, expect_start=True):
		self._settings_before = self.settings.exists() \
			and self.settings.read_bytes()
		result = run(
			[
				'cmd', '/c', str(self.project / LAUNCHER),
				str(demo_id), '5000', '1920', '1080'
			],
			capture_output=True, text=True, errors='replace', timeout=60,
			env=dict(
				os.environ, APPDATA=str(self.settings.parents[2]),
				TEMP=str(self.temp), FMAN_DEMO_SCRATCH=str(self.scratch),
				FMAN_PYTHON=sys.executable, TEST_RECORD=str(self.record),
				TEST_EXIT_CODE=str(exit_code)
			)
		)
		output = result.stdout + result.stderr
		self.assertEqual(
			(expect_start, exit_code if expect_start else 1),
			(self.record.exists(), result.returncode), output
		)
		return output

	def _check_nothing_changed(self):
		self.assertEqual(self._settings_before, self.settings.read_bytes())
		for path in self.others:
			self.assertTrue(path.exists(), path)
		self.assertEqual(['fman-demo-profile'], os.listdir(self.temp))
		if self.scratch.is_dir():
			self.assertEqual(['70-left'], os.listdir(self.scratch))
