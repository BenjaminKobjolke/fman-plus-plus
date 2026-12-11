import importlib.util
import json
import unittest
from pathlib import Path


CONNECTOR_AVAILABLE = (
	importlib.util.find_spec('automated_screenshot_connector') is not None
)
PROJECT_ROOT = Path(__file__).resolve().parents[5]


def _color_sequence(color):
	return [
		('PressKey', 'Ctrl+Shift+P', None, None),
		('Command', None, 'Set folder colour', None),
		('Command', None, color, None),
	]


class FolderColorsDemoTest(unittest.TestCase):
	def _input_sequence(self, demo):
		return [
			(step.__class__.__name__, getattr(step, 'chord', None),
			 getattr(step, 'text', None) or getattr(step, 'line', None),
			 getattr(step, 'name', None))
			for step in demo.steps
			if step.__class__.__name__ in
			('PressKey', 'TypeText', 'Command', 'Screenshot')
		]

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_demo_colors_three_folders_and_captures_four_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[53]
		self.assertEqual(demo.name, 'visual-folder-colors')
		sequence = self._input_sequence(demo)
		self.assertEqual(sequence[:23], [
			('PressKey', 'Ctrl+Shift+P', None, None),
			('TypeText', None, 'folder colour', None),
			('Screenshot', None, None, 'folder-colors-palette'),
			('PressKey', 'Escape', None, None),
			('PressKey', 'Home', None, None),
			('PressKey', 'Ctrl+Shift+P', None, None),
			('Command', None, 'Set folder colour', None),
			('Screenshot', None, None, 'folder-colors-picker'),
			('Command', None, 'red', None),
			('PressKey', 'Down', None, None),
			*_color_sequence('blue'),
			('PressKey', 'Down', None, None),
			*_color_sequence('purple'),
			('PressKey', 'Down', None, None),
			('Screenshot', None, None, 'folder-colors-listing'),
			('PressKey', 'Ctrl+Shift+P', None, None),
			('Command', None, 'select theme', None),
			('Command', None, 'Windows 11 Light', None),
			('Screenshot', None, None, 'folder-colors-windows-11-light'),
		])
		result_selected = sequence.index(
			('Screenshot', None, None, 'find-by-color-result-selected')
		)
		parent_focused = sequence.index(
			('Screenshot', None, None, 'find-by-color-parent-focused')
		)
		green_set = sequence.index(('Command', None, 'green', None))
		find_by_color = sequence.index(('Command', None, 'Find by colour', None))
		self.assertLess(green_set, find_by_color)
		self.assertEqual(sequence[23:result_selected + 1], [
			('PressKey', 'Home', None, None),
			('PressKey', 'Down', None, None),
			('PressKey', 'Return', None, None),
			('PressKey', 'Home', None, None),
			('PressKey', 'Down', None, None),
			*_color_sequence('green'),
			('PressKey', 'Ctrl+Up', None, None),
			('PressKey', 'Ctrl+Shift+P', None, None),
			('Command', None, 'Find by colour', None),
			('Command', None, 'green', None),
			('Screenshot', None, None, 'find-by-color-result-selected'),
		])
		self.assertEqual(
			sequence[result_selected + 1:parent_focused],
			[('PressKey', 'Return', None, None)],
		)
		self.assertEqual(
			sequence[parent_focused - 1],
			('PressKey', 'Return', None, None),
		)

	def test_demo_53_seeds_both_find_by_color_result_folders(self):
		launcher = (
			PROJECT_ROOT / 'tools' / 'create_media' / 'run_fman_demo.bat'
		).read_text()
		fixture_start = launcher.index('if "%1"=="53" (', launcher.index('REM Demo 53'))
		fixture_end = launcher.index('\n)\nREM Demo 26', fixture_start)
		fixture = launcher[fixture_start:fixture_end]
		self.assertIn('mkdir "!LEFT!\\projects\\alpha"', fixture)
		self.assertIn('mkdir "!LEFT!\\projects\\beta"', fixture)
		self.assertEqual(fixture.count('if errorlevel 1 ('), 2)
		self.assertIn('if "%1"=="53" set "SHOW_LOCATION_BARS=1"', launcher)

	def test_demo_is_registered_as_stills_only(self):
		config = json.loads(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'fman.json').read_text()
		)
		entry = next(item for item in config['demos'] if item['id'] == 53)
		self.assertEqual(entry['name'], 'visual-folder-colors')
		self.assertEqual(entry['formats'], [])


if __name__ == '__main__':
	unittest.main()
