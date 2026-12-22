import json
import unittest
from pathlib import Path

from automated_screenshot_connector import (
	Command, Pause, PressKey, Screenshot, TypeText,
)

from fman.impl.demo_scripts_selection import SELECTION_CLIPS

# docs/DEMOS.md: a prompt selects its prefilled text only on its second paint.
PROMPT_PAINT_SECONDS = 1.6


def _palette(command):
	return [PressKey('Ctrl+Shift+P'), Command(command)]


def _confirm_mask(command, mask):
	return [*_palette(command), TypeText(mask), PressKey('Return')]


class DemoSelectionTest(unittest.TestCase):
	def test_registered_demos_match_the_recorder_configuration(self):
		config_path = Path(__file__).parents[5] / 'tools' / 'create_media' / 'fman.json'
		configured = {demo['id']: demo['name'] for demo in json.loads(
			config_path.read_text(encoding='utf-8'),
		)['demos']}
		for demo_id, view in ((66, 'compact'), (67, 'thumbnail')):
			with self.subTest(view=view):
				demo = SELECTION_CLIPS[demo_id]
				self.assertEqual(demo.name, f'visual-{view}-selection')
				self.assertEqual(configured[demo_id], demo.name)

	def test_each_still_follows_its_confirmed_selection_command(self):
		for demo_id, view in ((66, 'compact'), (67, 'thumbnail')):
			with self.subTest(view=view):
				steps = [
					step for step in SELECTION_CLIPS[demo_id].steps
					if not isinstance(step, Pause)
				]
				self.assertEqual(steps, [
					*_palette(f'Toggle {view} view'), PressKey('Escape'),
					Screenshot(f'{view}-selection-baseline'),
					*_confirm_mask('Select group', '*.jpg'),
					Screenshot(f'{view}-selection-pattern'),
					*_palette('Invert selection'),
					Screenshot(f'{view}-selection-inverted'),
					*_confirm_mask('Deselect group', '*.txt'),
					Screenshot(f'{view}-selection-deselected-mask'),
					*_confirm_mask('Select group', '*.jpg'),
					*_palette('Deselect'),
					Screenshot(f'{view}-selection-cleared'),
				])

	def test_mask_prompts_are_painted_before_typing(self):
		for demo_id, demo in SELECTION_CLIPS.items():
			steps = demo.steps
			for index, step in enumerate(steps):
				if isinstance(step, TypeText):
					with self.subTest(demo_id=demo_id, index=index):
						pause = steps[index - 1]
						self.assertIsInstance(pause, Pause)
						self.assertGreaterEqual(pause.seconds, PROMPT_PAINT_SECONDS)


if __name__ == '__main__':
	unittest.main()
