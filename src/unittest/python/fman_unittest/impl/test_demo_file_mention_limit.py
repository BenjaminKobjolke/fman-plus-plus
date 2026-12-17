"""Focused tests for the large-folder FileMention recording demos."""

import json
import os
import tempfile
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from PyQt5.QtWidgets import QApplication, QWidget
from automated_screenshot_connector.steps import CustomStep, flatten

from fman.impl.demo_file_mention_limit import FileMentionLimitDemo
from fman.impl.demo_file_mention_steps import (
	CaptureFileMentionResult, FileMentionExpectation, FileMentionSnapshot,
	OpenFileMentionSearch, PrepareFileMentionDemo, is_settled_file_mention,
)
from fman.impl.demo import DemoPlayer
from fman.impl.demo_scripts import DEMOS, get_script
from core.commands.file_mention import progress_texts
from core.quicksearch_progress import mention_progress
from fman import translate
from fman.localization_keys import FILE_MENTION_TITLE, GOTO_TITLE


class FileMentionLimitDemoTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.project_root = Path(__file__).resolve().parents[5]

	def test_both_focused_demos_are_registered_with_the_recorder(self):
		with (self.project_root / 'tools/create_media/fman.json').open(
				encoding='utf-8') as config_file:
			config = json.load(config_file)
		demos = {entry['id']: entry for entry in config['demos']}

		for demo_id, name in (
				(62, 'visual-file-mention-limit'),
				(63, 'visual-file-mention-default')):
			with self.subTest(demo_id=demo_id):
				self.assertIn(demo_id, DEMOS)
				script = get_script(demo_id, [])
				self.assertEqual(name, script.name)
				self.assertEqual(name, demos[demo_id]['name'])
				self.assertEqual([], demos[demo_id]['formats'])
				self.assertEqual((1920, 1080), (
					demos[demo_id]['width'], demos[demo_id]['height']))

	def test_custom_capture_steps_survive_connector_flattening_once(self):
		for demo_id in (62, 63):
			custom_steps = [
				action.step for _, action in flatten(get_script(demo_id, []).steps)
				if isinstance(action, CustomStep)
			]
			self.assertTrue(custom_steps, f'demo {demo_id} has no custom steps')
			self.assertTrue(all(
					isinstance(step, (
						PrepareFileMentionDemo, OpenFileMentionSearch,
						CaptureFileMentionResult,
					))
				for step in custom_steps
			))

	def test_demo_player_dispatches_raw_custom_step_after_flattening(self):
		from automated_screenshot_connector.steps import DemoScript

		window = QWidget()
		self.addCleanup(window.close)
		client = MagicMock()
		player = DemoPlayer(
			window, client,
			DemoScript(id=62, name='test', steps=(PrepareFileMentionDemo(62),)),
			1, MagicMock(), plugin_support=MagicMock(),
		)
		with patch.object(FileMentionLimitDemo, 'prepare') as prepare:
			player._execute(player._actions[0][1])
		prepare.assert_called_once_with(PrepareFileMentionDemo(62))

	def test_opens_goto_with_a_qt_chord_then_advances_when_popup_is_visible(self):
		observer, _, _, advance, fail = self._observer()
		pane = SimpleNamespace(_widget=SimpleNamespace(
			_view_mode=SimpleNamespace(visible_view=lambda: observer._window),
		))
		observer._plugin_support.get_panes.return_value = [pane]
		with patch('fman.impl.demo_file_mention_limit.post_chord') as post:
			observer.open_search(OpenFileMentionSearch(
				FileMentionExpectation.CAPPED,
			))
		self.assertEqual('search_opening', observer._phase)
		post.assert_called_once_with(observer._window, 'Ctrl+P')
		visible = FileMentionSnapshot(
			title=translate(GOTO_TITLE), query='',
			progress_row_visible=False, progress_label_visible=False,
			busy_visible=False, progress_text='',
		)
		with patch.object(observer, '_current_snapshot', return_value=visible), \
				patch('fman.impl.demo_file_mention_limit.time.monotonic',
					  return_value=100):
			observer._poll()
		self.assertIsNone(observer._phase)
		advance.assert_called_once_with()
		fail.assert_not_called()

	def test_only_the_expected_settled_progress_text_is_a_success(self):
		expected_text = mention_progress(
			'count', 200_000, True, True, progress_texts(),
		)[1]
		capped = FileMentionSnapshot(
			title='File mention', query='@file_', progress_row_visible=True,
			progress_label_visible=True, busy_visible=False,
			progress_text=expected_text,
		)
		self.assertTrue(is_settled_file_mention(
			capped, FileMentionExpectation.CAPPED,
			title='File mention', query='@file_',
			expected_text=expected_text,
		))
		for changed in (
			{'progress_text': mention_progress(
				'count', 200_000, False, False, progress_texts(), checking=True,
			)[1]},
			{'progress_text': mention_progress(
				'count', 250_000, True, False, progress_texts(),
			)[1]},
			{'busy_visible': True},
			{'progress_row_visible': False},
			{'progress_label_visible': False},
			{'query': '@other'},
			{'title': 'Go To'},
		):
			with self.subTest(changed=changed):
				self.assertFalse(is_settled_file_mention(
					FileMentionSnapshot(**{**capped.__dict__, **changed}),
					FileMentionExpectation.CAPPED,
					title='File mention', query='@file_',
					expected_text=expected_text,
				))

	def test_default_capture_requires_the_full_untruncated_count(self):
		expected_text = mention_progress(
			'count', 250_000, True, False, progress_texts(),
		)[1]
		default = FileMentionSnapshot(
			title='File mention', query='@file_', progress_row_visible=True,
			progress_label_visible=True, busy_visible=False,
			progress_text=expected_text,
		)
		self.assertTrue(is_settled_file_mention(
			default, FileMentionExpectation.DEFAULT,
			title='File mention', query='@file_', expected_text=expected_text,
		))
		self.assertFalse(is_settled_file_mention(
			FileMentionSnapshot(**{
				**default.__dict__, 'progress_text': mention_progress(
					'count', 250_000, False, False, progress_texts(), checking=True,
				)[1],
			}),
			FileMentionExpectation.DEFAULT,
			title='File mention', query='@file_', expected_text=expected_text,
		))

	def _observer(self):
		window = QWidget()
		self.addCleanup(window.close)
		client = MagicMock()
		screenshots = MagicMock()
		screenshots.screenshot_png.return_value = b'png'
		advance = MagicMock()
		fail = MagicMock()
		observer = FileMentionLimitDemo(
			window, client, screenshots, advance, fail, MagicMock(),
		)
		self.addCleanup(observer.stop)
		return observer, client, screenshots, advance, fail

	def test_search_waits_for_popup_and_never_accepts_checking_text(self):
		observer, client, screenshots, advance, fail = self._observer()
		checking_text = mention_progress(
			'count', 200_000, False, False, progress_texts(), checking=True,
		)[1]
		final_text = mention_progress(
			'count', 200_000, True, True, progress_texts(),
		)[1]
		loading = FileMentionSnapshot(
			title='File mention', query='@file_', progress_row_visible=True,
			progress_label_visible=True, busy_visible=True,
			progress_text=checking_text,
		)
		settled = FileMentionSnapshot(
			title=translate(FILE_MENTION_TITLE), query='@file_',
			progress_row_visible=True,
			progress_label_visible=True, busy_visible=False,
			progress_text=final_text,
		)
		observer._phase = 'search'
		observer._expectation = FileMentionExpectation.CAPPED
		observer._deadline = 200
		observer._last_heartbeat = 99
		with patch.object(
			observer, '_current_snapshot', side_effect=[None, loading, settled],
		), patch('fman.impl.demo_file_mention_limit.time.monotonic',
				 side_effect=[100, 101, 102]):
			observer._poll()
			advance.assert_not_called()
			observer._poll()
			advance.assert_not_called()
			observer._poll()
		advance.assert_called_once_with()
		fail.assert_not_called()
		client.send_screenshot.assert_called_once_with(
			'file-mention-limit-result', png=b'png',
		)
		screenshots.screenshot_png.assert_called_once_with()

	def test_wrong_query_and_result_title_cannot_satisfy_search(self):
		observer, client, _, advance, fail = self._observer()
		expected_progress = mention_progress(
			'count', 250_000, True, False, progress_texts(),
		)[1]
		observer._phase = 'search'
		observer._expectation = FileMentionExpectation.DEFAULT
		observer._deadline = 200
		observer._last_heartbeat = 100
		wrong = FileMentionSnapshot(
			title='Go To', query='other', progress_row_visible=True,
			progress_label_visible=True, busy_visible=False,
			progress_text=expected_progress,
		)
		with patch.object(observer, '_current_snapshot', return_value=wrong), \
				patch('fman.impl.demo_file_mention_limit.time.monotonic',
					  return_value=101):
			observer._poll()
		self.assertEqual(wrong, observer._last_snapshot)
		client.send_screenshot.assert_not_called()
		advance.assert_not_called()
		fail.assert_not_called()

	def test_popup_without_progress_widgets_is_observed_as_not_settled(self):
		observer, _, _, _, _ = self._observer()
		popup = SimpleNamespace(
			isVisible=lambda: True,
			_header=SimpleNamespace(text=lambda: translate(GOTO_TITLE)),
			_query=SimpleNamespace(text=lambda: ''),
		)
		with patch('fman.impl.quicksearch.Quicksearch'), \
				patch.object(observer._window, 'findChildren', return_value=[popup]):
			snapshot = observer._current_snapshot()
		self.assertEqual(translate(GOTO_TITLE), snapshot.title)
		self.assertFalse(snapshot.progress_row_visible)
		self.assertFalse(snapshot.progress_label_visible)
		self.assertFalse(snapshot.busy_visible)
		self.assertEqual('', snapshot.progress_text)

	def test_search_timeout_captures_diagnostic_and_fails(self):
		observer, client, _, advance, fail = self._observer()
		loading = FileMentionSnapshot(
			title='File mention', query='@file_', progress_row_visible=True,
			progress_label_visible=True, busy_visible=True,
			progress_text='checking',
		)
		observer._phase = 'search'
		observer._expectation = FileMentionExpectation.DEFAULT
		observer._deadline = 100
		observer._last_heartbeat = 99
		with patch.object(observer, '_current_snapshot', return_value=loading), \
				patch('fman.impl.demo_file_mention_limit.time.monotonic',
					  return_value=101):
			observer._poll()
		client.send_screenshot.assert_called_once_with(
			'file-mention-default-timeout', png=b'png',
		)
		fail.assert_called_once_with()
		advance.assert_not_called()

	def test_listing_waits_for_the_exact_pane_path_and_row_count(self):
		observer, _, _, advance, fail = self._observer()
		model = SimpleNamespace(rowCount=lambda: 249_999)
		view = SimpleNamespace(model=lambda: model)
		pane_widget = SimpleNamespace(_view_mode=SimpleNamespace(
			visible_view=lambda: view,
		))
		pane = SimpleNamespace(
			_widget=pane_widget, get_path=lambda: 'file://C:/demo/large',
		)
		observer._options = SimpleNamespace(
			expectation=FileMentionExpectation.CAPPED,
			left_root=Path('C:/demo'), profile=Path('C:/profile'),
		)
		observer._plugin_support.get_panes.return_value = [pane]
		self.assertFalse(observer._listing_ready())
		model.rowCount = lambda: 250_000
		self.assertTrue(observer._listing_ready())
		self.assertEqual(0, advance.call_count)
		fail.assert_not_called()

	def test_fixture_setup_generates_files_and_preserves_sibling_data(self):
		spec = spec_from_file_location(
			'seed_file_mention_demo_integration_test',
			self.project_root / 'tools/create_media/seed_file_mention_demo.py',
		)
		seeder = module_from_spec(spec)
		spec.loader.exec_module(seeder)
		with tempfile.TemporaryDirectory() as temp_dir:
			temp = Path(temp_dir)
			root = temp / '62-left'
			root.mkdir()
			profile = temp / 'fman-file-mention-62-test'
			settings = profile / 'Plugins/User/Settings/Core Settings.json'
			settings.parent.mkdir(parents=True)
			settings.write_text(json.dumps({
				'quicksearch_progress': 'count',
				'file_index_max_entries': 200_000,
			}), encoding='utf-8')
			sibling = temp / 'sibling.txt'
			sibling.write_text('leave me alone', encoding='utf-8')
			with patch.dict(os.environ, {
				'TEMP': temp_dir,
				'FMAN_FILE_MENTION_PROFILE_ROOT': temp_dir,
			}), \
					patch.object(seeder, 'FILE_COUNT', 12):
				seeder.seed(62, root, profile)
			files = list((root / 'large').iterdir())
			manifest = json.loads(
				(profile / 'Local/file-mention-demo.json').read_text())
			self.assertEqual(12, len(files))
			self.assertTrue(all(path.is_file() for path in files))
			self.assertEqual(12, manifest['disk_count'])
			self.assertEqual('leave me alone', sibling.read_text())

	def test_fixture_setup_refuses_existing_target_before_writing(self):
		spec = spec_from_file_location(
			'seed_file_mention_demo_test',
			self.project_root / 'tools/create_media/seed_file_mention_demo.py',
		)
		seed_file_mention_demo = module_from_spec(spec)
		spec.loader.exec_module(seed_file_mention_demo)

		with tempfile.TemporaryDirectory() as temp_dir:
			temp = Path(temp_dir)
			root = temp / '62-left'
			profile = temp / 'fman-file-mention-62-test'
			root.mkdir()
			profile.mkdir()
			(target := root / 'large').mkdir()
			(target / 'keep.txt').write_text('keep', encoding='utf-8')
			with patch.dict(os.environ, {
				'TEMP': temp_dir,
				'FMAN_FILE_MENTION_PROFILE_ROOT': temp_dir,
			}):
				with self.assertRaises(FileExistsError):
					seed_file_mention_demo.seed(62, root, profile)
			self.assertEqual('keep', (target / 'keep.txt').read_text())
