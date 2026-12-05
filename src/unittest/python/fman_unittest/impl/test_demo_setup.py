import importlib.util
import json
import tomllib
import unittest
from pathlib import Path


CONNECTOR_AVAILABLE = (
	importlib.util.find_spec('automated_screenshot_connector') is not None
)


class DemoSetupTest(unittest.TestCase):
	def setUp(self):
		self.project_root = Path(__file__).resolve().parents[5]

	def test_demos_group_is_a_default_uv_group(self):
		with (self.project_root / 'pyproject.toml').open('rb') as pyproject_file:
			pyproject = tomllib.load(pyproject_file)

		self.assertIn('demos', pyproject['tool']['uv']['default-groups'])

	def test_release_freeze_excludes_the_connector(self):
		settings_path = self.project_root / 'src' / 'build' / 'settings' / 'base.json'
		with settings_path.open(encoding='utf-8') as settings_file:
			settings = json.load(settings_file)
		args = settings['extra_pyinstaller_args']
		self.assertIn(
			['--exclude-module', 'automated_screenshot_connector'],
			[
				args[index:index + 2]
				for index, arg in enumerate(args[:-1])
				if arg == '--exclude-module'
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_every_registered_demo_is_in_the_recorder_config(self):
		from fman.impl.demo_scripts import DEMOS, demo_ids

		config_path = self.project_root / 'tools' / 'create_media' / 'fman.json'
		with config_path.open(encoding='utf-8') as config_file:
			config = json.load(config_file)
		demos_by_id = {demo['id']: demo for demo in config['demos']}

		self.assertEqual(set(demo_ids()), set(demos_by_id))
		for demo_id, script in DEMOS.items():
			with self.subTest(demo_id=demo_id):
				self.assertEqual(demos_by_id[demo_id]['name'], script.name)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_pack_demo_takes_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[27]
		still_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'pack')
		self.assertEqual(
			still_names,
			[
				'pack-panes',
				'pack-prompt',
				'pack-network-result',
				'pack-password-prompt',
				'pack-password-result',
				'pack-here-result',
				'pack-missing-folder-alert',
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_file_mention_exclusions_demo_takes_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[28]
		still_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'file-mention-exclusions')
		self.assertEqual(
			still_names,
			[
				'file-mention-before',
				'file-mention-exclude-prompt',
				'file-mention-excluded',
				'file-mention-remove-quicksearch',
				'file-mention-included-again',
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_plugin_drop_claim_demo_takes_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[29]
		still_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'plugin-drop-claim')
		self.assertEqual(
			still_names,
			[
				'drop-before',
				'drop-claimed-by-plugin',
				'drop-default-copy-prompt',
				'drop-default-copied',
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_plugin_column_toggle_demo_takes_stills(self):
		from fman.impl.demo import ScreenStill
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[32]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]
		still_steps = [
			step for step in demo.steps
			if step.__class__.__name__ in ('Screenshot', 'ScreenStill')
		]

		self.assertEqual(demo.name, 'plugin-column-toggle')
		self.assertEqual(
			screenshot_names,
			[
				'column-shown',
				'column-palette-entry',
				'column-hidden-by-plugin',
				'column-shown-again',
			],
		)
		self.assertIsInstance(still_steps[-1], ScreenStill)
		self.assertEqual(still_steps[-1].name, 'column-hidden-after-restart')

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_narrow_pane_columns_demo_takes_stills(self):
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[34]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'narrow-pane-columns')
		self.assertEqual(
			screenshot_names,
			[
				'narrow-columns-equal',
				'narrow-columns-25',
				'narrow-columns-15',
				'narrow-columns-restored',
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_demos_record_opaque(self):
		from fman.impl.demo_scripts import DEMO_OPACITY

		self.assertEqual(1.0, DEMO_OPACITY)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_transfer_failure_demo_takes_retry_and_result_stills(self):
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		demo = DIALOG_CLIPS[19]
		still_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ in ('ScreenStill', 'Screenshot')
		]

		self.assertEqual(demo.name, 'transfer-failure')
		self.assertEqual(
			still_names,
			[
				'transfer-failure-retry-question',
				'transfer-failure-retry-again',
				'transfer-failure-copied-rest',
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_dialogs_after_video_demo_takes_video_and_dialog_stills(self):
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		demo = DIALOG_CLIPS[20]
		still_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ in ('ScreenStill', 'Screenshot')
		]

		self.assertEqual(demo.name, 'dialogs-after-video')
		self.assertEqual(
			still_names,
			[
				'after-video-playing',
				'after-video-closed',
				'after-video-delete-confirm',
				'after-video-delete-cancelled',
				'after-video-command-palette',
				'after-video-copy-prompt',
				'after-video-overwrite',
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_dialogs_demo_takes_a_still_of_each_dialog(self):
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		demo = DIALOG_CLIPS[11]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(
			screenshot_names,
			[
				'dialog-copy-prompt',
				'dialog-overwrite',
				'dialog-delete-confirm',
				'dialog-delete-permanently-confirm',
				'dialog-copy-prompt-no-title-bar',
				'dialog-delete-confirm-no-title-bar',
			],
		)
		command_lines = [
			step.line for step in demo.steps
			if step.__class__.__name__ == 'Command'
		]
		self.assertEqual(
			command_lines,
			[
				'toggle title bar', 'copy', 'delete', 'toggle title bar',
			],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_links_demo_takes_a_still_of_each_link_screen(self):
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		demo = DIALOG_CLIPS[12]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'links')
		self.assertEqual(
			screenshot_names,
			['links-panes', 'link-target-palette', 'link-target-prompt'],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_context_menu_demo_takes_palette_and_menu_stills(self):
		from fman.impl.demo import OpenContextMenu
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		demo = DIALOG_CLIPS[13]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'context-menu')
		self.assertEqual(
			screenshot_names,
			['run-as-admin-palette', 'run-as-admin-context-menu'],
		)
		self.assertEqual(
			sum(isinstance(step, OpenContextMenu) for step in demo.steps),
			1,
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_context_menu_demo_never_presses_return(self):
		from automated_screenshot_connector.steps import PressReturn, SendKey, flatten
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		actions = [action for _, action in flatten(DIALOG_CLIPS[13].steps)]
		self.assertFalse(any(isinstance(action, PressReturn) for action in actions))
		self.assertFalse(
			any(
				isinstance(action, SendKey)
				and action.chord.casefold() in ('return', 'enter')
				for action in actions
			)
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_command_palette_demo_takes_palette_and_pane_stills(self):
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		demo = DIALOG_CLIPS[14]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'command-palette')
		self.assertEqual(
			screenshot_names,
			[
				'confirmation-toggles-palette',
				'recent-commands-empty-palette',
				'go-to-network-palette',
				'go-to-network-pane',
			],
		)
		self.assertEqual(
			[
				step.text for step in demo.steps
				if step.__class__.__name__ == 'TypeText'
			],
			[
				'confirmation',
				'go to network',
			],
		)
		self.assertEqual(
			[
				step.line for step in demo.steps
				if step.__class__.__name__ == 'Command'
			],
			[
				'toggle hidden files',
				'toggle folder tree',
				'select all',
			],
		)
		recent_palette_index = next(
			index for index, step in enumerate(demo.steps)
			if getattr(step, 'name', None) == 'recent-commands-empty-palette'
		)
		self.assertEqual(
			[
				step.chord for step in demo.steps[:recent_palette_index]
				if step.__class__.__name__ == 'PressKey'
			][-2:],
			['Ctrl+Shift+P', 'Backspace'],
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_viewer_palette_demo_takes_next_file_still(self):
		from fman.impl.demo_scripts_dialogs import DIALOG_CLIPS

		demo = DIALOG_CLIPS[24]
		screenshot_index = next(
			index for index, step in enumerate(demo.steps)
			if step.__class__.__name__ == 'Screenshot'
		)

		self.assertEqual(demo.name, 'viewer-palette')
		self.assertEqual(
			[step.name for step in demo.steps
			 if step.__class__.__name__ == 'Screenshot'],
			['viewer-palette-next-file'],
		)
		self.assertEqual(
			next(
				step.text for step in reversed(demo.steps[:screenshot_index])
				if step.__class__.__name__ == 'TypeText'
			),
			'nex',
		)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_listing_theme_colors_demo_takes_a_still_per_theme(self):
		from automated_screenshot_connector.steps import CustomStep, flatten
		from fman.impl.demo_scripts import build_themes_script
		from fman.impl.demo_scripts_listing import FILE_COLOR_THEMES, LISTING_CLIPS

		demo = LISTING_CLIPS[23]
		actions = [
			action.step if isinstance(action, CustomStep) else action
			for _, action in flatten(demo.steps)
		]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]
		first_theme_still = next(
			index for index, step in enumerate(demo.steps)
			if step.__class__.__name__ == 'Screenshot'
			and step.name.startswith('theme-colors-')
			and step.name != 'theme-colors-start'
		)
		toggle_file_coloring = next(
			index for index, step in enumerate(demo.steps)
			if step.__class__.__name__ == 'Command'
			and step.line == 'toggle file coloring'
		)
		toggle_status_bar = next(
			index for index, step in enumerate(demo.steps)
			if step.__class__.__name__ == 'Command'
			and step.line == 'toggle status bar'
		)
		toggle_location_bars = next(
			index for index, step in enumerate(demo.steps)
			if step.__class__.__name__ == 'Command'
			and step.line == 'toggle pane location bars'
		)
		themes_screenshots = [
			step.name for step in build_themes_script(['A']).steps
			if step.__class__.__name__ == 'Screenshot'
		]

		self.assertEqual(demo.name, 'listing-theme-colors')
		self.assertEqual(
			screenshot_names,
			['theme-colors-start']
			+ ['theme-colors-' + name for name in FILE_COLOR_THEMES],
		)
		self.assertLess(toggle_file_coloring, first_theme_still)
		self.assertLess(toggle_status_bar, first_theme_still)
		self.assertLess(toggle_location_bars, first_theme_still)
		move_off_archive = next(
			index for index, action in enumerate(actions)
			if action.__class__.__name__ == 'SendKey' and action.chord == 'Down'
		)
		start_still = next(
			index for index, action in enumerate(actions)
			if action.__class__.__name__ == 'SendScreenshot'
			and action.name == 'theme-colors-start'
		)
		self.assertLess(move_off_archive, start_still)
		self.assertEqual(
			sum(
				action.__class__.__name__ == 'SendKey'
				and action.chord in ('Up', 'Down')
				for action in actions
			),
			1,
		)
		self.assertEqual(themes_screenshots, ['A'])

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_listing_demo_takes_file_age_and_location_bar_stills(self):
		from automated_screenshot_connector.steps import CustomStep, flatten
		from fman.impl.demo import ExpectChildWindow, LaunchFman, ScreenStill
		from fman.impl.demo_scripts_listing import LISTING_CLIPS

		demo = LISTING_CLIPS[15]
		screenshot_names = [
			step.name for step in demo.steps
			if step.__class__.__name__ == 'Screenshot'
		]
		command_lines = [
			step.line if step.__class__.__name__ == 'Command' else step.text
			for step in demo.steps
			if step.__class__.__name__ in ('Command', 'TypeText')
		]
		actions = [
			action.step if isinstance(action, CustomStep) else action
			for _, action in flatten(demo.steps)
		]

		self.assertEqual(demo.name, 'listing')
		self.assertEqual(
			screenshot_names, [
				'listing-panes', 'listing-file-age',
				'listing-file-colors', 'listing-file-colors-with-age',
				'listing-location-bars-hidden', 'listing-location-bars-shown',
			],
		)
		self.assertEqual(command_lines, [
			'toggle file age shading', 'toggle file age shading',
			'toggle file coloring', 'toggle file age shading',
			'toggle file age shading', 'toggle file coloring',
			'toggle pane location bars', 'toggle pane location bars',
			'toggle pane location bars',
		])
		launches = [action for action in actions if isinstance(action, LaunchFman)]
		self.assertEqual(launches, [LaunchFman(('--new-instance', 'after-restart'))])
		child_windows = [
			action for action in actions if isinstance(action, ExpectChildWindow)
		]
		self.assertEqual(len(child_windows), 1)
		self.assertEqual(child_windows[0].folder, 'after-restart')
		toggle_chars = 'toggle pane location bars'
		last_toggle_start = max(
			index for index in range(len(actions) - len(toggle_chars) + 1)
			if all(
				action.__class__.__name__ == 'InsertChar'
				and action.char == char
				for action, char in zip(
					actions[index:index + len(toggle_chars)], toggle_chars
				)
			)
		)
		last_toggle_index = last_toggle_start + len(toggle_chars) - 1
		launch_index = actions.index(launches[0])
		child_window_index = actions.index(child_windows[0])
		after_restart_still_index = next(
			index for index, action in enumerate(actions)
			if getattr(action, 'name', None) == 'listing-location-bars-after-restart'
		)
		self.assertIsInstance(actions[after_restart_still_index], ScreenStill)
		shown_still_index = next(
			index for index, action in enumerate(actions)
			if getattr(action, 'name', None) == 'listing-location-bars-shown'
		)
		self.assertLess(last_toggle_index, launch_index)
		self.assertLess(launch_index, child_window_index)
		self.assertLess(child_window_index, after_restart_still_index)
		self.assertLess(shown_still_index, after_restart_still_index)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_single_instance_demo_records_both_launch_outcomes(self):
		from automated_screenshot_connector.steps import CustomStep, flatten
		from fman.impl.demo import (
			ExpectChildWindow, ExpectForwarded, LaunchFman,
		)
		from fman.impl.demo_scripts_launch import (
			LAUNCH_CLIPS, LISTENING_DEMO_IDS,
		)

		actions = [
			action.step if isinstance(action, CustomStep) else action
			for _, action in flatten(LAUNCH_CLIPS[18].steps)
		]
		launches = [action for action in actions if isinstance(action, LaunchFman)]
		self.assertEqual(launches, [
			LaunchFman(('--new-instance', 'opened-by-new-instance')),
			LaunchFman(('forwarded-to-original',)),
		])
		expect_window_index = next(
			index for index, action in enumerate(actions)
			if isinstance(action, ExpectChildWindow)
		)
		self.assertEqual(
			actions[expect_window_index].folder, 'opened-by-new-instance',
		)
		new_window_index = next(
			index for index, action in enumerate(actions)
			if getattr(action, 'name', None) == 'single-instance-new-window'
		)
		self.assertLess(expect_window_index, new_window_index)
		forwarded_index = next(
			index for index, action in enumerate(actions)
			if isinstance(action, ExpectForwarded)
		)
		self.assertLess(
			forwarded_index,
			next(
				index for index, action in enumerate(actions)
				if getattr(action, 'name', None)
				== 'single-instance-forwarded-to-original'
			),
		)
		self.assertEqual(
			[
				action.name for action in actions
				if getattr(action, 'name', None) in (
					'single-instance-primary',
					'single-instance-new-window',
					'single-instance-forwarded-to-original',
				)
			],
			[
				'single-instance-primary',
				'single-instance-new-window',
				'single-instance-forwarded-to-original',
			],
		)
		self.assertIn(18, LISTENING_DEMO_IDS)

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_usage_consent_demo_takes_question_and_toggle_stills(self):
		from automated_screenshot_connector.steps import (
			CustomStep, SendKey, SendScreenshot, flatten,
		)
		from fman.impl.demo_scripts_launch import (
			CONSENT_DEMO_IDS, LAUNCH_CLIPS,
		)

		demo = LAUNCH_CLIPS[25]
		actions = [
			action.step if isinstance(action, CustomStep) else action
			for _, action in flatten(demo.steps)
		]
		screenshot_names = [
			action.name for action in actions
			if isinstance(action, SendScreenshot)
		]
		question_index = next(
			index for index, action in enumerate(actions)
			if isinstance(action, SendScreenshot)
			and action.name == 'usage-consent-question'
		)
		first_key_after_question = next(
			action for action in actions[question_index + 1:]
			if isinstance(action, SendKey)
		)

		self.assertEqual(CONSENT_DEMO_IDS, frozenset({25}))
		self.assertEqual(demo.name, 'usage-consent')
		self.assertEqual(
			screenshot_names,
			[
				'usage-consent-question',
				'usage-consent-answered',
				'usage-statistics-palette',
				'usage-statistics-toggled',
			],
		)
		self.assertEqual(first_key_after_question.chord, 'Escape')

	@unittest.skipUnless(
		CONNECTOR_AVAILABLE,
		'automated-screenshot-connector is not installed in this environment',
	)
	def test_properties_demo_takes_native_dialog_stills_and_closes_between_them(self):
		from automated_screenshot_connector.steps import (
			CustomStep, SendKey, SendScreenshot, Wait, flatten,
		)
		from fman.impl.demo import (
			CloseNativeDialogs, RaiseNativeDialogs, ScreenStill,
		)
		from fman.impl.demo_scripts import DEMOS

		demo = DEMOS[26]
		actions = [
			(delay, action.step if isinstance(action, CustomStep) else action)
			for delay, action in flatten(demo.steps)
		]
		still_names = [
			action.name for _, action in actions
			if isinstance(action, ScreenStill)
		]

		self.assertEqual(demo.name, 'properties')
		self.assertEqual(
			still_names,
			[
				'properties-file',
				'properties-cascade',
				'properties-bottom-edge',
			],
		)
		self.assertFalse(any(
			isinstance(action, SendScreenshot) for _, action in actions
		))
		for index, (_, action) in enumerate(actions):
			if not isinstance(action, ScreenStill):
				continue
			previous_key = next(
				candidate for _, candidate in reversed(actions[:index])
				if isinstance(candidate, SendKey)
			)
			self.assertEqual(previous_key.chord, 'Alt+Enter')
			self.assertIsInstance(actions[index - 1][1], RaiseNativeDialogs)
			if index < len(actions) - 1:
				self.assertIsInstance(actions[index + 1][1], Wait)
				self.assertGreaterEqual(actions[index + 1][0], 1000)
				self.assertIsInstance(actions[index + 2][1], CloseNativeDialogs)


if __name__ == '__main__':
	unittest.main()
