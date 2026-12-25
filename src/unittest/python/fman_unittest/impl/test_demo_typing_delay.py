"""Verify that typing-delay stills capture the waiting UI before Enter."""

import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch

from automated_screenshot_connector import DemoClient
from automated_screenshot_connector.steps import (
	CustomStep, DemoScript, SendScreenshot, flatten,
)
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QTableView, QWidget

from fman import QuicksearchItem
from fman.impl.controller import Controller
from fman.impl.demo import DemoPlayer
from fman.impl.demo_scripts import get_script
from fman.impl.demo_typing_delay import CaptureWhileWaiting, capture_while_waiting
from fman.impl.quicksearch import Quicksearch
from fman.impl.scripting.automation import AutomationActions
from fman.impl.widgets import DirectoryPaneWidget, FilterBar
from fman_unittest.impl.filter_bar_test import _Rows
from fman_unittest.impl.quicksearch_test import _CSS, _StubApp


_MEDIA = Path(__file__).resolve().parents[5] / 'tools/create_media'
_DEMO_ID = 71
_STILL = 'typing-delay-test'


class DemoTypingDelayTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.client = MagicMock(spec=DemoClient)
		self.screenshots = MagicMock(spec=AutomationActions)
		self.screenshots.screenshot_png.return_value = b'png'

	def test_demo_is_registered_with_the_recorder(self):
		config = json.loads((_MEDIA / 'fman.json').read_text(encoding='utf-8'))
		entry = next(
			(demo for demo in config['demos'] if demo['id'] == _DEMO_ID), None,
		)
		self.assertIsNotNone(entry)
		self.assertEqual('visual-typing-delay', entry['name'])
		self.assertEqual(entry['name'], get_script(_DEMO_ID, []).name)
		self.assertEqual([], entry['formats'])
		self.assertEqual((1920, 1080), (entry['width'], entry['height']))

	def test_nine_unique_stills_and_waiting_steps_survive_flattening(self):
		steps = get_script(_DEMO_ID, []).steps
		actions = [action for _, action in flatten(steps)]
		waiting = [step for step in steps if isinstance(step, CaptureWhileWaiting)]
		custom = [action.step for action in actions if isinstance(action, CustomStep)]
		self.assertEqual(3, len(waiting))
		self.assertEqual(len(waiting), len(custom))
		for expected, received in zip(waiting, custom):
			self.assertIs(expected, received)
		names = [
			action.name for action in actions if isinstance(action, SendScreenshot)
		]
		names.extend(step.still for step in waiting)
		expected_names = {
			f'typing-delay-{part}-{state}'
			for part, final in (('files', 'result'), ('contents', 'result'),
				('filter', 'opened'))
			for state in ('before', 'waiting', final)
		}
		self.assertEqual(9, len(names))
		self.assertEqual(expected_names, set(names))

	def test_search_still_keeps_the_old_rows_and_height(self):
		popup, old_rows = self._quicksearch(None)
		height = popup.height()

		def screenshot_png():
			self.assertEqual('notes', popup._query.text())
			self.assertEqual(old_rows, popup._curr_items)
			self.assertEqual(height, popup.height())
			label = popup._progress_label
			self.assertGreaterEqual(label.width(), label.sizeHint().width())
			return b'png'

		self.screenshots.screenshot_png.side_effect = screenshot_png
		self.assertTrue(capture_while_waiting(
			CaptureWhileWaiting('notes', _STILL), popup._query, self.client,
			self.screenshots,
		))
		self.client.send_screenshot.assert_called_once_with(_STILL, png=b'png')

	def test_already_settled_search_fails_without_a_still(self):
		popup, _ = self._quicksearch([QuicksearchItem('new row')])
		with self.assertLogs('fman.impl.demo_typing_delay', level='ERROR') as log:
			self.assertFalse(capture_while_waiting(
				CaptureWhileWaiting('notes', _STILL), popup._query, self.client,
				self.screenshots,
			))
		self.assertIn(_STILL, log.output[0])
		self.assertIn('notes', log.output[0])
		self.screenshots.screenshot_png.assert_not_called()
		self.client.send_screenshot.assert_not_called()

	def test_filter_still_precedes_enter_and_enter_sees_the_filtered_cursor(self):
		pane = _FilterPane.__new__(_FilterPane)
		QWidget.__init__(pane)
		self.addCleanup(pane.close)
		pane.resize(600, 400)
		model = _Rows(['archive', 'projects', 'reports'])
		view = QTableView(pane)
		view.setModel(model)
		view.setCurrentIndex(model.index(0, 0))
		# A plain QTableView can consume letters for its own keyboard search.
		target = QWidget(pane)
		pane._filter_bar = FilterBar(pane, model, view)
		pane._controller = MagicMock(spec=Controller)
		pane._controller.is_shortcut.return_value = False
		pane._controller.handle_nonexistent_shortcut.return_value = False
		pane.show()
		opened = []

		def screenshot_png():
			self.assertEqual([], opened)
			self.assertEqual(0, model.updates)
			self.assertEqual('archive', view.currentIndex().data())
			self.assertEqual('rep', pane._filter_bar._input.text())
			return b'png'

		def handle_shortcut(_, event):
			if event.key() != Qt.Key_Return:
				return False
			self.client.send_screenshot.assert_called_once_with(_STILL, png=b'png')
			opened.append(view.currentIndex().data())
			return True

		self.screenshots.screenshot_png.side_effect = screenshot_png
		pane._controller.handle_shortcut.side_effect = handle_shortcut
		with patch('fman.impl.typing_delay.typing_delay_ms', return_value=150):
			self.assertTrue(capture_while_waiting(
				CaptureWhileWaiting('rep', _STILL, press_return=True), target,
				self.client, self.screenshots,
			))
		self.assertEqual(['reports'], model.names())
		self.assertEqual(['reports'], opened)

	def test_player_advances_on_success_and_closes_once_on_failure(self):
		window = QWidget()
		self.addCleanup(window.close)
		step = CaptureWhileWaiting('notes', _STILL)
		player = DemoPlayer(
			window, self.client, DemoScript(_DEMO_ID, 'test', (step,)),
			1, self.screenshots, plugin_support=MagicMock(),
		)
		action = player._actions[0][1]
		with patch('fman.impl.demo.capture_while_waiting',
				side_effect=[True, False]) as capture, \
				patch.object(player, '_target', return_value=window), \
				patch.object(player, '_advance') as advance, \
				patch.object(self.app, 'quit'):
			player._execute(action)
			capture.assert_called_once_with(step, window, self.client, self.screenshots)
			advance.assert_called_once_with()
			self.client.close.assert_not_called()
			player._execute(action)
			advance.assert_called_once_with()
			self.client.close.assert_called_once_with()

	def test_launcher_creates_filter_folders_and_shows_location_bars(self):
		launcher = (_MEDIA / 'run_fman_demo.bat').read_text(encoding='utf-8')
		lines = launcher.splitlines()
		gate = f'if "%1"=="{_DEMO_ID}"'
		self.assertIn(f'{gate} set "SHOW_LOCATION_BARS=1"', lines)
		for folder in ('archive', 'projects', 'reports'):
			self.assertIn(f'{gate} mkdir "%LEFT%\\{folder}"', lines)
		self.assertIn(
			f'{gate} >"%LEFT%\\reports\\summary.txt" echo Quarterly totals', lines,
		)

	def _quicksearch(self, next_rows):
		parent = QWidget()
		parent.resize(1600, 900)
		parent.show()
		self.addCleanup(parent.close)
		old_rows = [QuicksearchItem('old row'), QuicksearchItem('another row')]
		query = ''

		def get_items(text):
			nonlocal query
			query = text
			return next_rows if query else old_rows

		def get_progress():
			if query and next_rows is None:
				return True, 'Searching 0 / 21 files'
			return False, '18 files searched'

		popup = Quicksearch(parent, _StubApp(), _CSS, get_items,
			get_progress=get_progress)
		self.addCleanup(popup.close)
		popup.show()
		popup._resize_to(1000)
		self.app.processEvents()
		return popup, old_rows


class _FilterPane(DirectoryPaneWidget):
	def keyPressEvent(self, event):
		self._on_key_pressed(event)
