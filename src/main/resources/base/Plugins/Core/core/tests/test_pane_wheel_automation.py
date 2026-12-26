"""Verify wheel delivery reaches the file list and its real Core zoom commands."""

from contextlib import ExitStack
from unittest import TestCase
from unittest.mock import patch

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication, QWidget

from core.commands import pane_view
from core.tests.commands import FakeWindow
from fman.impl.controller import Controller
from fman.impl.scripting.automation import AutomationActions
from fman.impl.scripting.wheel_input import WheelRequest
from fman.impl.util.qt.wheel_zoom import CtrlWheelZoom
from fman.impl.view import FileListView
from fman_unittest.impl.view.compact_view_test import StubPaneModel


class _ControlledTimer(QTimer):
	def start(self, interval: int) -> None:
		self.setInterval(interval)
		self.pending = True

	def finish(self) -> None:
		self.pending = False
		self.timeout.emit()


class _FileListModel(StubPaneModel):
	def set_num_rows_to_preload(self, num_rows: int) -> None:
		"""All test rows are already in memory."""


class _CommandPane:
	"""Resolve the controller's command names to the production command classes."""

	def __init__(self, window: FakeWindow) -> None:
		self.window = window
		self._commands = {
			'increase_pane_font_size': pane_view.IncreasePaneFontSize(self),
			'decrease_pane_font_size': pane_view.DecreasePaneFontSize(self),
		}

	def get_commands(self) -> dict[str, pane_view.DirectoryPaneCommand]:
		return self._commands

	def run_command(self, name: str) -> None:
		self._commands[name]()

	def is_thumbnail_view(self) -> bool:
		return False


class PaneWheelAutomationTest(TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self) -> None:
		self.widget = QWidget()
		self.widget.resize(360, 240)
		self.addCleanup(self.widget.deleteLater)
		self.addCleanup(self.widget.close)
		self.window = FakeWindow()
		self.window._widget = self.widget
		self.pane = _CommandPane(self.window)
		self.window._panes.append(self.pane)
		self.view = FileListView(self.widget, lambda *_: [])
		self.view.setGeometry(10, 10, 320, 200)
		self.model = _FileListModel([f'item-{row:02d}.txt' for row in range(50)])
		self.view.setModel(self.model)
		controller = Controller(None, None, None, None, None)
		controller._panes[self.widget] = self.pane
		zoom = CtrlWheelZoom(lambda delta: controller.on_zoom_step(self.widget, delta))
		self.view.wheel_event_filter = zoom.handle
		self.widget.show()
		self.app.processEvents()

		self.saved = {'pane_font_size': 10}
		self.feedback = []
		patches = self.enterContext(ExitStack())
		patches.enter_context(patch.object(pane_view, 'QTimer', _ControlledTimer))
		patches.enter_context(patch.object(pane_view, '_base_pane_font_size', 9))
		patches.enter_context(patch.object(
			pane_view, 'pane_font', side_effect=lambda _pane: self.view.font()))
		patches.enter_context(patch(
			'core.font_size.get_setting',
			side_effect=lambda _file, key: self.saved[key]))
		patches.enter_context(patch(
			'core.font_size.save_setting',
			side_effect=lambda _file, key, value: self.saved.update({key: value})))
		self.apply = patches.enter_context(patch.object(
			pane_view, '_apply_to_all_panes'))
		patches.enter_context(patch.object(
			pane_view, 'show_status_message', side_effect=self._record_feedback))
		self.actions = AutomationActions(self.widget, None)

	def _record_feedback(self, text: str, timeout_secs: int) -> None:
		self.feedback.append((
			text, self.saved['pane_font_size'], self.window._pane_zoom_timer.pending,
			self.apply.call_count, timeout_secs,
		))

	def _wheel(self, steps: int) -> None:
		viewport = self.view.viewport()
		point = viewport.mapTo(self.widget, viewport.rect().center())
		self.actions.wheel_at(WheelRequest(point.x(), point.y(), steps))
		self.app.processEvents()

	def test_each_target_appears_while_font_application_is_pending(self) -> None:
		self.actions.key_down('Ctrl')
		targets = ((1, 11), (1, 12), (-1, 11))
		for count, (steps, size) in enumerate(targets, start=1):
			self._wheel(steps)
			self.assertEqual(count, len(self.feedback))
			self.assertEqual(
				(f'Font size {size}', size, True, 0, 3), self.feedback[-1])

		self.actions.key_up('Ctrl')
		before = self.view.verticalScrollBar().value()
		self._wheel(-1)
		self.assertGreater(self.view.verticalScrollBar().value(), before)
		self.assertEqual(11, self.saved['pane_font_size'])
		self.assertEqual(3, len(self.feedback))

		timer = self.window._pane_zoom_timer
		self.assertTrue(timer.isSingleShot())
		self.assertEqual(300, timer.interval())
		timer.finish()
		self.apply.assert_called_once_with(self.window, 11)

	def test_wheel_feedback_honors_the_font_size_clamps(self) -> None:
		self.actions.key_down('Ctrl')
		for steps, size in ((1, 40), (-1, 6)):
			self.saved['pane_font_size'] = size
			self._wheel(steps)
			self.assertEqual(
				(f'Font size {size}', size, True, 0, 3), self.feedback[-1])
		self.assertEqual(2, len(self.feedback))
