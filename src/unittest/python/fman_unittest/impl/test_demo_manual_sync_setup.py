"""Verify the focused clip and run a copy of the real batch launcher."""

import json
import os
import sys
from pathlib import Path
from shutil import copy, copytree
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless


ROOT = Path(__file__).resolve().parents[5]
MEDIA = Path('tools/create_media')
LAUNCHER = MEDIA / 'run_fman_demo.bat'
ID = 73
NAME = 'visual-manual-sync'
STILLS = (
	'manual-sync-settings-status-start',
	'manual-sync-settings-status-result',
	'manual-sync-plugins-status-start',
	'manual-sync-plugins-status-result',
	'manual-sync-dialog-on',
	'manual-sync-settings-dialog-start',
	'manual-sync-settings-dialog-result',
	'manual-sync-plugins-dialog-start',
	'manual-sync-plugins-dialog-result',
	'manual-sync-dialog-off',
)

STAND_IN = '''
import json
import os
import sys
from pathlib import Path

profile = Path(os.environ['FMAN_DATA_DIRECTORY'])
Path(os.environ['TEST_RECORD']).write_text(json.dumps({
	'args': sys.argv[1:],
	'profile': str(profile),
	'owner': os.environ.get('FMAN_MANUAL_SYNC_PROFILE'),
	'keyring': os.environ['PYTHON_KEYRING_BACKEND'],
	'fake': (profile / 'Plugins/User/DemoAccount/demo_account/sync_fixture.py')
		.is_file(),
	'local': sorted(p.name for p in (profile / 'Local').iterdir()),
}), encoding='utf-8')
sys.exit(int(os.environ['TEST_EXIT_CODE']))
'''


class RegistryTest(TestCase):
	def test_focused_stills_and_original_account_demo(self):
		from fman.impl.demo_scripts import get_script
		from fman.impl.demo_scripts_manual_sync import MANUAL_SYNC_STEPS

		script = get_script(ID, [])
		self.assertEqual((ID, NAME), (script.id, script.name))
		self.assertEqual('fman-account', get_script(16, []).name)
		self.assertEqual(STILLS, tuple(
			still for step in script.steps if isinstance(step, MANUAL_SYNC_STEPS)
			for still in step.stills
		))
		catalogue = json.loads((ROOT / MEDIA / 'fman.json').read_text('utf-8'))
		entry, = [demo for demo in catalogue['demos'] if demo['id'] == ID]
		self.assertEqual({
			'id': ID, 'name': NAME, 'fps': 2, 'formats': [],
			'width': 1920, 'height': 1080,
		}, entry)


@skipUnless(sys.platform == 'win32', 'The recorder launcher is a batch file')
class LauncherTest(TestCase):
	def setUp(self) -> None:
		directory = TemporaryDirectory()
		self.addCleanup(directory.cleanup)
		root = Path(directory.name).resolve()
		self.project = root / 'project'
		self.temp = root / 'temp'
		self.scratch = root / 'scratch'
		self.appdata = root / 'appdata'
		self.record = root / 'record.json'
		(self.project / MEDIA).mkdir(parents=True)
		for path in (LAUNCHER, MEDIA / 'demo_Theme_default.css',
				Path('tools/find_build_python.bat')):
			copy(ROOT / path, self.project / path)
		self.plugin = self.project / MEDIA / 'DemoAccount'
		copytree(ROOT / MEDIA / 'DemoAccount', self.plugin)
		(self.project / 'examples/left_pane').mkdir(parents=True)
		copytree(ROOT / 'examples/right_pane', self.project / 'examples/right_pane')
		main = self.project / 'src/main/python/fman/main.py'
		main.parent.mkdir(parents=True)
		main.write_text(STAND_IN, 'utf-8')
		self.sentinels = (
			self.appdata / 'fman/Local/Settings.json',
			self.temp / 'fman-demo-profile/Plugins/kept.txt',
			self.scratch / '72-left/kept.txt',
		)
		for path in self.sentinels:
			path.parent.mkdir(parents=True)
			path.write_text('{}', 'utf-8')

	def test_each_take_is_fresh_and_returns_the_app_exit_code(self):
		previous_profile = None
		for exit_code in (0, 7):
			with self.subTest(exit_code=exit_code):
				self._launch(exit_code, exit_code)
				started = json.loads(self.record.read_text('utf-8'))
				profile = Path(started['profile'])
				self.assertEqual(profile, Path(started['owner']))
				self.assertNotEqual(previous_profile, profile)
				self.assertEqual(self.temp, profile.parent)
				self.assertTrue(profile.name.startswith('fman-manual-sync-'))
				self.assertTrue(started['fake'])
				self.assertEqual(['Settings.json'], started['local'])
				self.assertEqual('keyring.backends.null.Keyring', started['keyring'])
				for pane in map(Path, started['args'][-2:]):
					self.assertEqual(self.scratch, pane.parents[1])
					self.assertFalse(pane.parent.exists())
				self._assert_cleanup()
				previous_profile = profile

	def test_missing_fake_refuses_to_launch_and_cleans_up(self):
		self.plugin.rename(self.plugin.with_name('missing-demo-account'))
		self._launch(0, 1)
		self.assertFalse(self.record.exists())
		self._assert_cleanup()

	def _launch(self, app_exit: int, expected_exit: int) -> None:
		result = run(
			['cmd', '/c', str(self.project / LAUNCHER), str(ID),
			 '5000', '1920', '1080'],
			capture_output=True, text=True, errors='replace', timeout=20,
			env=dict(
				os.environ, APPDATA=str(self.appdata), TEMP=str(self.temp),
				FMAN_DEMO_SCRATCH=str(self.scratch), FMAN_PYTHON=sys.executable,
				TEST_RECORD=str(self.record), TEST_EXIT_CODE=str(app_exit),
			),
		)
		self.assertEqual(
			expected_exit, result.returncode, result.stdout + result.stderr,
		)

	def _assert_cleanup(self) -> None:
		self.assertEqual(['fman-demo-profile'], os.listdir(self.temp))
		self.assertEqual(['72-left'], os.listdir(self.scratch))
		for path in self.sentinels:
			self.assertEqual('{}', path.read_text('utf-8'))
