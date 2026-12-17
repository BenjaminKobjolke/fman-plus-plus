"""Focused tests for the demo-owned text viewer tail fixture."""

from importlib.util import find_spec
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from dataclasses import replace
from unittest import TestCase
from unittest.mock import MagicMock, create_autospec, patch
import unittest

from PyQt5.QtCore import QEventLoop, QTimer
from PyQt5.QtGui import QTextCursor
from PyQt5.QtWidgets import QApplication, QPlainTextEdit, QWidget

from fman import DirectoryPane
from fman.impl.demo_textviewer_tail import (
	TAIL_STILL_NAMES, ObserveTailDemo, TailDemoPhase,
)
from fman.impl.plugins import PluginSupport
from fman.impl.scripting.automation import AutomationActions

CONNECTOR_AVAILABLE = find_spec('automated_screenshot_connector') is not None
if CONNECTOR_AVAILABLE:
	from automated_screenshot_connector import DemoClient
	from automated_screenshot_connector.steps import CustomStep, DemoScript
	from fman.impl.demo import DemoPlayer
	from fman.impl.demo_scripts import DEMOS


@unittest.skipUnless(
	CONNECTOR_AVAILABLE,
	'automated-screenshot-connector is not installed in this environment',
)
class DemoTextViewerTailTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.temp = TemporaryDirectory()
		self.addCleanup(self.temp.cleanup)
		scratch = patch.dict(os.environ, {'FMAN_DEMO_SCRATCH': self.temp.name})
		scratch.start()
		self.addCleanup(scratch.stop)
		self.path = Path(self.temp.name) / '9-left' / 'service.log'
		self.path.parent.mkdir()
		seed = ''.join(f'seed line {i}\n' for i in range(40))
		self.path.write_text(seed, encoding='utf-8')
		self.window = QWidget()
		self.addCleanup(self.window.close)
		self.viewer = QPlainTextEdit()
		self.viewer._path = str(self.path)
		self.viewer._tail = True
		self.viewer.resize(320, 100)
		self.viewer.setPlainText(self.path.read_text(encoding='utf-8'))
		self.viewer.moveCursor(QTextCursor.End)
		self.viewer.show()
		self.watcher = QTimer(self.viewer)
		self.watcher.setInterval(500)
		self.signature = self._signature()
		self.watcher.timeout.connect(self._poll_fixture)
		self.watcher.start()
		self.viewer._watcher = self.watcher
		pane = MagicMock(spec=DirectoryPane)
		pane.get_mounted_widget.return_value = self.viewer
		self.plugin_support = MagicMock(spec=PluginSupport)
		self.plugin_support.get_panes.return_value = [pane]
		self.client = MagicMock(spec=DemoClient)
		self.screenshots = MagicMock(spec=AutomationActions)
		self.screenshots.screenshot_png.return_value = b'png'
		self.advance = create_autospec(lambda: None)
		# Not self.fail: that would disable TestCase.fail and its assertions.
		self.fail_demo = create_autospec(lambda: None)
		self.app.processEvents()
		self.viewer.verticalScrollBar().setValue(
			self.viewer.verticalScrollBar().maximum())

	def _demo(self, expected_path):
		return ObserveTailDemo(
			self.window, self.client, self.screenshots, self.advance,
			self.fail_demo, self.plugin_support, expected_path=expected_path,
		)

	def _signature(self):
		stat = self.path.stat()
		return stat.st_mtime_ns, stat.st_size

	def _poll_fixture(self):
		if not self.path.exists():
			return
		signature = self._signature()
		if signature != self.signature:
			self.signature = signature
			self.viewer.setPlainText(self.path.read_text(encoding='utf-8'))
			self.viewer.moveCursor(QTextCursor.End)
			self.viewer.verticalScrollBar().setValue(
				self.viewer.verticalScrollBar().maximum())

	def test_demo_still_names_are_the_three_documented_states(self):
		self.assertEqual(TAIL_STILL_NAMES, (
			'tail-initial', 'tail-open-writer-flushed', 'tail-recreated',
		))

	def test_close_is_idempotent_and_stops_observation(self):
		demo = self._demo(self.path)
		demo._capture_after_paint('pending', lambda: None)
		self.assertTrue(demo._settle_timer.isActive())
		demo.close()
		demo.close()
		self.assertFalse(demo._timer.isActive())
		self.assertFalse(demo._settle_timer.isActive())
		self.assertIsNone(demo._writer)

	def test_unexpected_viewer_path_fails_without_touching_fixture(self):
		original = self.path.read_bytes()
		self.viewer._path = str(self.path.with_name('other.log'))
		demo = self._demo(self.path)
		demo.run(TailDemoPhase.CAPTURE)
		self.assertTrue(self.path.exists())
		self.assertEqual(original, self.path.read_bytes())
		self.fail_demo.assert_called_once_with()

	def test_path_outside_the_demo_left_folder_fails_without_touching_it(self):
		with TemporaryDirectory() as outside:
			for folder in (Path(outside), Path(self.temp.name)):
				with self.subTest(folder=folder):
					escaping = folder / 'service.log'
					escaping.write_text('keep me', encoding='utf-8')
					self.viewer._path = str(escaping)
					self.fail_demo.reset_mock()
					demo = self._demo(escaping)
					self.addCleanup(demo.close)
					demo.run(TailDemoPhase.CAPTURE)
					self.fail_demo.assert_called_once_with()
					self.client.send_screenshot.assert_not_called()
					self.assertIsNone(demo._state)
					self.assertEqual('keep me', escaping.read_text(encoding='utf-8'))

	def test_missing_mounted_viewer_fails_without_touching_fixture(self):
		original = self.path.read_bytes()
		pane = self.plugin_support.get_panes.return_value[0]
		pane.get_mounted_widget.return_value = None
		demo = self._demo(self.path)
		demo.run(TailDemoPhase.CAPTURE)
		self.assertEqual(original, self.path.read_bytes())
		self.fail_demo.assert_called_once_with()

	def test_run_captures_flushed_open_writer_and_recreated_tail(self):
		demo = self._demo(self.path)
		writer_open_at_capture = {}
		self.client.send_screenshot.side_effect = lambda name, **_: (
			writer_open_at_capture.__setitem__(name, demo._writer is not None)
		)
		loop = QEventLoop()
		advanced, failed = [], []
		demo._advance = lambda: (advanced.append(True), loop.quit())
		demo._fail = lambda: (failed.append(True), loop.quit())
		timeout = QTimer()
		timeout.setSingleShot(True)
		timeout.timeout.connect(loop.quit)
		timeout.start(9000)
		self.addCleanup(demo.close)
		self.addCleanup(timeout.stop)

		demo.run(TailDemoPhase.CAPTURE)
		if not advanced and not failed:
			loop.exec_()

		self.assertFalse(failed)
		self.assertEqual(
			[call.args[0] for call in self.client.send_screenshot.call_args_list],
			list(TAIL_STILL_NAMES),
		)
		self.assertTrue(writer_open_at_capture[TAIL_STILL_NAMES[1]])
		self.assertIn('DEMO-TAIL-RECREATED-FILE', self.viewer.toPlainText())
		self.assertEqual(
			self.viewer.verticalScrollBar().value(),
			self.viewer.verticalScrollBar().maximum(),
		)
		self.assertTrue(advanced)
		self.assertIsNone(demo._writer)
		self.assertTrue(self.path.exists())

	def test_timeout_closes_open_writer_and_stops_observation(self):
		demo = self._demo(self.path)
		demo.run(TailDemoPhase.CAPTURE)
		demo._settle_timer.timeout.emit()
		self.fail_demo.reset_mock()
		self.assertIsNotNone(demo._writer)
		demo._state = replace(demo._state, deadline=time.monotonic() - 1)
		demo._check()
		self.fail_demo.assert_called_once_with()
		self.assertIsNone(demo._writer)
		self.assertFalse(demo._timer.isActive())


@unittest.skipUnless(
	CONNECTOR_AVAILABLE,
	'automated-screenshot-connector is not installed in this environment',
)
class TailDemoPlaybackTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def _player(self, steps):
		window = QWidget()
		self.addCleanup(window.close)
		player = DemoPlayer(
			window, MagicMock(spec=DemoClient),
			DemoScript(id=99, name='test', steps=steps), 1,
			MagicMock(spec=AutomationActions),
			plugin_support=MagicMock(spec=PluginSupport),
		)
		player._tail_demo = MagicMock(spec=ObserveTailDemo)
		return player

	def test_demo_keeps_video_and_adds_stills(self):
		demo = DEMOS[9]
		project_root = Path(__file__).resolve().parents[5]
		config_path = project_root / 'tools' / 'create_media' / 'fman.json'
		config = json.loads(config_path.read_text(encoding='utf-8'))
		configured = next(item for item in config['demos'] if item['id'] == 9)
		self.assertEqual(demo.name, 'feature-tail')
		self.assertIn('mp4', configured['formats'])
		self.assertIn('png', configured['formats'])
		self.assertIn(TailDemoPhase.CAPTURE, demo.steps)

	def test_step_is_dispatched_once_and_waits_for_async_completion(self):
		player = self._player((TailDemoPhase.CAPTURE,))
		with patch.object(player, '_advance') as advance:
			self.assertEqual(len(player._actions), 1)
			action = player._actions[0][1]
			self.assertIsInstance(action, CustomStep)
			self.assertIs(action.step, TailDemoPhase.CAPTURE)
			player._execute(action)

		player._tail_demo.run.assert_called_once_with(TailDemoPhase.CAPTURE)
		advance.assert_not_called()

	def test_demo_is_closed_on_success_and_failure(self):
		for finish in ('_finish', '_fail'):
			with self.subTest(finish=finish):
				player = self._player(())
				with patch('fman.impl.demo.QApplication.instance', return_value=None):
					getattr(player, finish)()
				player._tail_demo.close.assert_called_once_with()


if __name__ == '__main__':
	unittest.main()
