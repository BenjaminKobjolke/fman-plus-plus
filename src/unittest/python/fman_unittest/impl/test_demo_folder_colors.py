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
		self.assertEqual(self._input_sequence(demo), [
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

	def test_demo_is_registered_as_stills_only(self):
		config = json.loads(
			(PROJECT_ROOT / 'tools' / 'create_media' / 'fman.json').read_text()
		)
		entry = next(item for item in config['demos'] if item['id'] == 53)
		self.assertEqual(entry['name'], 'visual-folder-colors')
		self.assertEqual(entry['formats'], [])


if __name__ == '__main__':
	unittest.main()
