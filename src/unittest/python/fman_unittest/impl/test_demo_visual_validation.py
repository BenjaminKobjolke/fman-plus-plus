import importlib.util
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
		self.assertEqual(goto_demo.name, 'visual-goto-multiword')
		self.assertEqual(archive_demo.name, 'visual-archive-progress')
		self.assertEqual(
			settings_demo.name, 'visual-settings-save-new-default',
		)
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


if __name__ == '__main__':
	unittest.main()
