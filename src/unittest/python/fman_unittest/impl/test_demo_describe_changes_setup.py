"""Exercise the actual Describe changes batch launcher in a temporary checkout."""

import json
import os
import sys
from pathlib import Path
from shutil import copy, copytree
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from uuid import UUID


ROOT = Path(__file__).resolve().parents[5]
MEDIA = Path('tools/create_media')
LAUNCHER = MEDIA / 'run_fman_demo.bat'
HISTORY_FIXTURE = MEDIA / 'DemoDescribeChanges/Core Settings.json'
FONT = MEDIA / 'demo_Theme_default.css'
STAND_IN = '''
import json
import os
import sys
from pathlib import Path

profile = Path(os.environ['FMAN_DATA_DIRECTORY'])
Path(os.environ['TEST_RECORD']).write_text(json.dumps({
	'args': sys.argv[1:],
	'profile': str(profile),
	'scratch': os.environ['FMAN_DEMO_SCRATCH'],
	'owner': os.environ.get('FMAN_MANUAL_SYNC_PROFILE'),
	'keyring': os.environ['PYTHON_KEYRING_BACKEND'],
	'profile_files': {
		p.relative_to(profile).as_posix(): p.read_text(encoding='utf-8-sig')
		for p in profile.rglob('*') if p.is_file()
		and p.suffix in ('.css', '.json')
	},
	'fake': (profile / 'Plugins/User/DemoAccount/demo_account/__init__.py')
		.is_file(),
	'pane_items': [sorted(p.name for p in Path(arg).iterdir())
		for arg in sys.argv[-2:]],
}), encoding='utf-8')
sys.exit(int(os.environ['TEST_EXIT_CODE']))
'''


@skipUnless(sys.platform == 'win32', 'The recorder launcher is a batch file')
class DescribeChangesLauncherTest(TestCase):
	def setUp(self) -> None:
		root = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.project = root / 'project'
		self.temp = root / 'temp'
		self.scratch = root / 'scratch'
		self.appdata = root / 'appdata'
		self.record = root / 'record.json'
		(self.project / MEDIA).mkdir(parents=True)
		for path in (LAUNCHER, FONT, Path('tools/find_build_python.bat')):
			copy(ROOT / path, self.project / path)
		self.plugin = self.project / MEDIA / 'DemoAccount'
		copytree(ROOT / MEDIA / 'DemoAccount', self.plugin)
		self.history = {'describe_changes_history': ['Synthetic test description']}
		self.fixture = self.project / HISTORY_FIXTURE
		self.fixture.parent.mkdir()
		self.fixture.write_text(json.dumps(self.history), 'utf-8')
		self._write('examples/left_pane/a.txt', 'Left file')
		self._write('examples/right_pane/b.txt', 'Right file')
		self._write('src/main/python/fman/main.py', STAND_IN)
		self.sentinels = (
			self.appdata / 'fman/Local/Settings.json',
			self.appdata / 'fman/Themes/Dark.json',
			self.appdata / 'fman/Plugins/User/Settings/Core Settings.json',
			self.temp / 'fman-demo-profile/Plugins/kept.txt',
			self.scratch / '74-left/kept.txt',
		)
		for path in self.sentinels:
			path.parent.mkdir(parents=True, exist_ok=True)
			path.write_text('{"personal": true}', 'utf-8')

	def test_fresh_profile_and_scratch_are_cleaned_for_both_app_outcomes(self) -> None:
		takes = set()
		for exit_code in (0, 7):
			with self.subTest(exit_code=exit_code):
				self._launch(exit_code, exit_code)
				started = json.loads(self.record.read_text('utf-8'))
				profile = Path(started['profile'])
				scratch = Path(started['scratch'])
				self.assertEqual(self.temp, profile.parent)
				self.assertEqual(self.scratch, scratch.parent)
				prefix = 'fman-describe-changes-'
				self.assertTrue(profile.name.startswith(prefix))
				take = UUID(profile.name.removeprefix(prefix))
				self.assertNotIn(take, takes)
				takes.add(take)
				self.assertEqual(f'describe-changes-{take}', scratch.name)
				self.assertIsNone(started['owner'])
				self.assertEqual('keyring.backends.null.Keyring', started['keyring'])
				self.assertTrue(started['fake'])
				files = started['profile_files']
				self.assertEqual({
					'Local/Settings.json',
					'Plugins/User/DemoFont/Theme.css',
					'Plugins/User/Settings/Core Settings.json',
				}, files.keys())
				self.assertEqual({
					'theme': 'Dark', 'language': 'en', 'status_bar_visible': True,
					'usage_metrics': False, 'error_reports': False,
				}, json.loads(files['Local/Settings.json']))
				self.assertEqual(self.history, json.loads(
					files['Plugins/User/Settings/Core Settings.json'],
				))
				self.assertEqual((ROOT / FONT).read_text('utf-8'),
					files['Plugins/User/DemoFont/Theme.css'])
				self.assertEqual(['--automation-demo', '74'], started['args'][:2])
				self.assertEqual([['a.txt', 'b.txt'], []], started['pane_items'])
				for pane in map(Path, started['args'][-2:]):
					self.assertEqual(scratch, pane.parent)
				self._assert_cleanup()

	def test_missing_history_refuses_to_launch_and_cleans_up(self) -> None:
		self.fixture.unlink()
		self._assert_setup_failure()

	def test_missing_fake_account_refuses_to_launch_and_cleans_up(self) -> None:
		self.plugin.rename(self.plugin.with_name('missing-demo-account'))
		self._assert_setup_failure()

	def _assert_setup_failure(self) -> None:
		self._launch(0, 1)
		self.assertFalse(self.record.exists())
		self._assert_cleanup()

	def _write(self, relative_path: str, content: str) -> None:
		path = self.project / relative_path
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(content, 'utf-8')

	def _launch(self, app_exit: int, expected_exit: int) -> None:
		result = run(
			['cmd', '/c', str(self.project / LAUNCHER), '74', '5000', '1920', '1080'],
			capture_output=True, text=True, errors='replace', timeout=10,
			env=dict(
				os.environ, APPDATA=str(self.appdata), TEMP=str(self.temp),
				FMAN_DEMO_SCRATCH=str(self.scratch), FMAN_PYTHON=sys.executable,
				FMAN_MANUAL_SYNC_PROFILE='stale-owner',
				TEST_RECORD=str(self.record), TEST_EXIT_CODE=str(app_exit),
			),
		)
		self.assertEqual(
			expected_exit, result.returncode, result.stdout + result.stderr,
		)

	def _assert_cleanup(self) -> None:
		self.assertEqual(['fman-demo-profile'], os.listdir(self.temp))
		self.assertEqual(['74-left'], os.listdir(self.scratch))
		for path in self.sentinels:
			self.assertEqual('{"personal": true}', path.read_text('utf-8'))
