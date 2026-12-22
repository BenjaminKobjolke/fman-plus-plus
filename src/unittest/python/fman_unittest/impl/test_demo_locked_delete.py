"""Registry and dispatch tests for locked-delete screenshot demos."""

import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from PyQt5.QtWidgets import QApplication, QDialog, QMessageBox, QWidget
from automated_screenshot_connector.steps import CustomStep, flatten

from fman.impl.demo import DemoPlayer
from fman.impl.demo_scripts import DEMOS, get_script
from fman.impl.demo_scripts_locked_delete import RunLockedDeleteDemo
from fman.impl.demo_locked_delete import LockedDeleteDemo
from fman.impl.demo_locked_delete_fixture import LockedDeleteFixture


class OffscreenMessageBox(QMessageBox):
	"""Skip the native window menu, which the offscreen platform lacks."""

	def showEvent(self, event):
		QDialog.showEvent(self, event)


class LockedDeleteDemoTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_demo_registry_and_recorder_config_match(self):
		root = Path(__file__).resolve().parents[5]
		config = json.loads((root / 'tools/create_media/fman.json').read_text())
		entries = {entry['id']: entry for entry in config['demos']}
		for demo_id, name in (
				(68, 'visual-locked-delete-trash'),
				(69, 'visual-locked-delete-permanent')):
			with self.subTest(demo_id=demo_id):
				self.assertIn(demo_id, DEMOS)
				self.assertEqual(name, get_script(demo_id, []).name)
				self.assertEqual(name, entries[demo_id]['name'])
				self.assertEqual([], entries[demo_id]['formats'])
				self.assertEqual(1920, entries[demo_id]['width'])
				self.assertEqual(1080, entries[demo_id]['height'])

	def test_each_demo_runs_single_and_multiple_locker_scenarios(self):
		for demo_id, mode in ((68, 'trash'), (69, 'permanent')):
			actions = [action for _, action in flatten(get_script(demo_id, []).steps)]
			self.assertEqual(2, len(actions))
			self.assertTrue(all(isinstance(action, CustomStep) for action in actions))
			self.assertEqual([
				RunLockedDeleteDemo(mode, 1), RunLockedDeleteDemo(mode, 2),
			], [action.step for action in actions])

	def test_demo_player_dispatches_locked_delete_request(self):
		from automated_screenshot_connector.steps import DemoScript
		window = QWidget()
		self.addCleanup(window.close)
		player = DemoPlayer(window, MagicMock(),
			DemoScript(id=68, name='test', steps=()), 1, MagicMock(),
			plugin_support=MagicMock())
		request = RunLockedDeleteDemo('trash', 1)
		# Import is intentionally local to the dispatch method.
		with patch('fman.impl.demo_locked_delete.LockedDeleteDemo') as demo:
			player._run_locked_delete_step(request)
			demo.assert_called_once()
			demo.return_value.run.assert_called_once_with(request)

	def test_observer_finds_a_real_visible_message_box_child(self):
		window = QWidget()
		self.addCleanup(window.close)
		observer = LockedDeleteDemo(
			window, MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock())
		self.addCleanup(observer.close)
		message = OffscreenMessageBox(window)
		message.setText('real widget')
		message.show()
		self.app.processEvents()
		self.assertIs(message, observer._visible_dialog())

	def test_unexpected_lock_owner_prevents_every_dialog_action(self):
		for phase in ('error-initial', 'error-repeat'):
			with self.subTest(phase=phase):
				observer, message = self._show_locked_error(phase)
				with self._lock_owners(99, 100):
					with self.assertRaisesRegex(
							RuntimeError, 'Unexpected lock owners'):
						observer._handle_error()
				self.assertTrue(message.isVisible())

	def test_owned_lock_owner_allows_ending_the_process(self):
		observer, message = self._show_locked_error('error-repeat')
		with self._lock_owners(99) as find:
			observer._handle_error()
		paths = [str(path) for path in observer._fixture.files]
		find.assert_called_once_with(paths, paths)
		self.assertFalse(message.isVisible())
		self.assertEqual('helpers-ended', observer._phase)

	def test_failed_fixture_cleanup_can_be_retried(self):
		observer = self._observer()
		fixture = MagicMock(spec=LockedDeleteFixture)
		fixture.close.side_effect = [RuntimeError('still locked'), None]
		observer._fixture = fixture
		with self.assertLogs('fman.impl.demo_locked_delete', 'ERROR'):
			self.assertFalse(observer.close())
		self.assertTrue(observer.close())
		self.assertTrue(observer.close())
		self.assertEqual(2, fixture.close.call_count)

	def _observer(self):
		window = QWidget()
		self.addCleanup(window.close)
		observer = LockedDeleteDemo(
			window, MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock())
		self.addCleanup(observer.close)
		return observer

	def _show_locked_error(self, phase):
		observer = self._observer()
		child = MagicMock(spec=subprocess.Popen)
		child.pid = 99
		child.poll.return_value = None
		fixture = LockedDeleteFixture('helper.ps1')
		fixture.files.append(fixture.directory / 'locked file 1.txt')
		fixture._children.append((child, fixture.directory / 'ready-1.txt'))
		observer._fixture = fixture
		observer._step = RunLockedDeleteDemo('trash', 1)
		observer._phase = phase
		message = OffscreenMessageBox(observer._window)
		message.setText('In use by helper (PID 99). This discards unsaved work.')
		message.addButton('End process', QMessageBox.YesRole)
		message.setDefaultButton(message.addButton('Close', QMessageBox.NoRole))
		message.show()
		return observer, message

	def _lock_owners(self, *pids):
		return patch(
			'core.fs.local.lock_finder.find_locking_processes',
			return_value=[SimpleNamespace(pid=pid) for pid in pids])
