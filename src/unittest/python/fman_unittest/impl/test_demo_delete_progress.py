import importlib.util
import tempfile
import unittest
from pathlib import Path


CONNECTOR_AVAILABLE = (
	importlib.util.find_spec('automated_screenshot_connector') is not None
)


class DemoDeleteProgressTest(unittest.TestCase):
	def setUp(self):
		self.project_root = Path(__file__).resolve().parents[5]

	def test_seed_creates_repeatable_trash_and_permanent_fixtures(self):
		helper_path = (
			self.project_root / 'tools' / 'create_media'
			/ 'seed_delete_progress_demo.py'
		)
		spec = importlib.util.spec_from_file_location(
			'seed_delete_progress_demo', helper_path,
		)
		helper = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(helper)
		helper.FILE_COUNT = 5

		with tempfile.TemporaryDirectory() as left_folder:
			left = Path(left_folder)
			(left / 'keep.txt').write_text('keep', encoding='utf-8')
			helper.seed(left)
			generated_file = (
				left / helper.FOLDER_NAME / helper.ACTIONS[0]
				/ f'{helper.ACTIONS[0]}_00000.txt'
			)
			generated_file.write_bytes(b'changed')
			helper.seed(left)

			for action in helper.ACTIONS:
				with self.subTest(action=action):
					files = sorted(
						(left / helper.FOLDER_NAME / action).iterdir(),
					)
					self.assertEqual(
						[file.name for file in files],
						[
							f'{action}_{index:05d}.txt'
							for index in range(5)
						],
					)
					self.assertTrue(all(file.is_file() for file in files))
					self.assertTrue(all(
						file.read_bytes() == helper.FILE_CONTENT
						for file in files
					))
			self.assertEqual(
				(left / 'keep.txt').read_text(encoding='utf-8'), 'keep',
			)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_demos_capture_active_and_canceled_trash_and_permanent_tasks(self):
		from fman.impl.demo_scripts import DEMOS

		for demo_id, action in ((36, 'trash'), (37, 'permanent')):
			with self.subTest(action=action):
				demo = DEMOS[demo_id]
				still_names = [
					step.name for step in demo.steps
					if step.__class__.__name__ in ('Screenshot', 'ScreenStill')
				]
				self.assertEqual(demo.name, f'delete-{action}-progress')
				self.assertEqual(
					still_names,
					[
						f'delete-{action}-progress-window',
						f'delete-{action}-progress-screen',
						f'delete-{action}-progress-canceled',
					],
				)
				self.assertEqual(
					[
						step.chord for step in demo.steps
						if step.__class__.__name__ == 'PressKey'
					].count('Escape'),
					1,
				)


if __name__ == '__main__':
	unittest.main()
