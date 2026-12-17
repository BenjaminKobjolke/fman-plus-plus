import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


class LargeLocalDemoTest(unittest.TestCase):
	def setUp(self):
		self.project_root = Path(__file__).resolve().parents[5]
		spec = importlib.util.spec_from_file_location(
			'seed_large_local_demo',
			self.project_root / 'tools' / 'create_media' / 'seed_large_local_demo.py',
		)
		self.seeder = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(self.seeder)

	def test_seeds_5000_nonempty_files_without_touching_sibling(self):
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp) / '61-left'
			root.mkdir()
			sentinel = Path(tmp) / 'sentinel.txt'
			sentinel.write_text('keep')
			self.seeder.seed(root)
			files = sorted((root / 'large').iterdir())
			self.assertEqual(5000, len(files))
			self.assertEqual('file_00000.txt', files[0].name)
			self.assertEqual('file_04999.txt', files[-1].name)
			self.assertTrue(all(path.stat().st_size for path in files))
			self.assertGreater(len({path.stat().st_mtime for path in files}), 1)
			self.assertEqual('keep', sentinel.read_text())

	def test_refuses_existing_fixture_and_wrong_root(self):
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp) / '61-left'
			root.mkdir()
			(root / 'large').mkdir()
			with self.assertRaises(FileExistsError):
				self.seeder.seed(root)
			with self.assertRaises(ValueError):
				self.seeder.seed(Path(tmp) / 'other')

	def test_demo_registration_matches_recorder_config_and_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[61]
		self.assertEqual('visual-large-local-folder', demo.name)
		self.assertEqual(
			['large-local-folder-top', 'large-local-folder-bottom'],
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
		)
		config_path = self.project_root / 'tools/create_media/fman.json'
		config = json.loads(config_path.read_text())
		entry = next(item for item in config['demos'] if item['id'] == 61)
		self.assertEqual(demo.name, entry['name'])
		self.assertEqual([], entry['formats'])
