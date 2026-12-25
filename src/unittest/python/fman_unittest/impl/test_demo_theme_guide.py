import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace


PROJECT_ROOT = Path(__file__).resolve().parents[5]
CORE_PATH = (
	PROJECT_ROOT / 'src' / 'main' / 'resources' / 'base' / 'Plugins' / 'Core'
)
if str(CORE_PATH) not in sys.path:
	sys.path.insert(0, str(CORE_PATH))


class ThemeGuideDemoTest(unittest.TestCase):
	def test_demo_is_registered_with_the_expected_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[58]
		self.assertEqual(demo.name, 'visual-theme-guide')
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ in ('Screenshot', 'ScreenStill')],
			[
				'theme-guide-folder',
				'theme-guide-agents-md',
				'theme-guide-schema',
				'theme-guide-source-glass',
				'theme-guide-new-theme-prompt',
				'theme-guide-copy-active',
				'theme-guide-copy-file',
				'theme-guide-copy-json',
			],
		)
		self.assertFalse(any(
			step.__class__.__name__ == 'TypeText'
			and ' ' in step.text
			for step in demo.steps
		))
		self.assertIn('Demo*Glass*copy.json', [
			step.text for step in demo.steps
			if step.__class__.__name__ == 'TypeText'
		])
		self.assertIn('theme.schema.json', [
			step.text for step in demo.steps
			if step.__class__.__name__ == 'TypeText'
		])
		steps = demo.steps
		schema_filter = next(
			index for index, step in enumerate(steps)
			if step.__class__.__name__ == 'TypeText'
			and step.text == 'theme.schema.json'
		)
		self.assertTrue(any(
			step.__class__.__name__ == 'PressKey' and step.chord == 'Home'
			for step in steps[schema_filter + 1:schema_filter + 4]
		))
		self.assertTrue(any(
			step.__class__.__name__ == 'Command' and step.line == 'view file'
			for step in steps[schema_filter + 1:schema_filter + 10]
		))

	def test_filterbar_wildcard_excludes_source_and_unrelated_files(self):
		from fman.impl.widgets import FilterBar

		class Model:
			def add_filter(self, callback):
				self.filter = callback
			def sourceModel(self):
				return self
			def update(self):
				self.updated = True

		model = Model()
		state = SimpleNamespace(
			_model=model, _select_row_with_prefix=lambda text: None)
		FilterBar._apply_filter(state, 'Demo*Glass*copy.json')
		visible = [name for name in (
			'Demo Glass.json', 'Demo Glass copy.json', 'Notes.txt'
		) if FilterBar._accepts(state, 'file:///Themes/' + name)]
		self.assertEqual(visible, ['Demo Glass copy.json'])
		self.assertTrue(model.updated)

	def test_recorder_config_and_fixture_are_registered(self):
		config = json.loads(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'fman.json')
			.read_text(encoding='utf-8')
		)
		entry = next(item for item in config['demos'] if item['id'] == 58)
		self.assertEqual(entry['name'], 'visual-theme-guide')
		self.assertEqual(entry['formats'], [])
		self.assertEqual((entry['width'], entry['height'], entry['fps']),
			(1920, 1080, 2))

		fixture_dir = PROJECT_ROOT / 'tools' / 'create_media' / 'DemoThemeGuide'
		from fman.impl.glass import load_glass
		self.assertEqual(load_glass('Demo Glass', [fixture_dir]), 'medium')

		launcher = (
			PROJECT_ROOT / 'tools' / 'create_media' / 'run_fman_demo.bat'
		).read_text(encoding='utf-8')
		self.assertIn('if "%1"=="58"', launcher)
		self.assertIn('DemoThemeGuide', launcher)


if __name__ == '__main__':
	unittest.main()
