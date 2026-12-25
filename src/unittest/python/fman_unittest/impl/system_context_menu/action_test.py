"""Real helpers whose Windows action runs on; owns a Qt application."""

from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuCancelled, ShellInvoked
from fman.impl.system_context_menu.process import HelperSession
from fman_unittest.impl.system_context_menu.helper_process_case import \
	REQUEST, SupervisorCase, is_running
from fman_unittest.impl.system_context_menu.helper_stand_in import \
	ACTION_FILE_VARIABLE, LONG_SECONDS
from pathlib import Path
from PyQt5.QtCore import QProcess
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import skipUnless
from unittest.mock import patch

import os
import signal

if is_windows():
	from fman_unittest.impl.system_context_menu.hidden_desktop import \
		run_real_actions


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class ActiveActionTest(SupervisorCase):
	def setUp(self):
		super().setUp()
		self.file = Path(self.enterContext(TemporaryDirectory()), 'action')
		self.enterContext(
			patch.dict(os.environ, {ACTION_FILE_VARIABLE: str(self.file)})
		)

	def test_slow_action_is_left_alone(self):
		start = monotonic()
		self.assertEqual(ShellInvoked(), self._show('slow_action'))
		self.assertEqual(1, self.supervisor.active_action_count)
		self._wait_for_exit()
		self.assertGreater(monotonic() - start, LONG_SECONDS)
		self._assert_nothing_active_or_reported()

	def test_fman_works_while_an_action_runs(self):
		self._show('hang_in_action')
		self.assertEqual(MenuCancelled(), self._show('cancel'))
		self.assertEqual(1, self.supervisor.active_action_count)

	def test_action_needs_the_answer_of_fman(self):
		self.assertEqual(ShellInvoked(), self._show('act_when_allowed'))
		self._wait_for_exit()
		self.assertTrue(self.file.exists())

	def test_no_action_starts_after_fman_hung_up(self):
		# As if fman gave up just when the user chose an action.
		with patch.object(
			HelperSession, '_on_reply',
			lambda session, _: session._finish(MenuCancelled())
		):
			self.assertEqual(MenuCancelled(), self._show('act_when_allowed'))
			self._wait_for_exit()
		self.assertFalse(self.file.exists())

	def test_stop_ends_only_the_helper(self):
		self._show('launch_and_hang')
		self.wait_until(self.file.exists)
		program = int(self.file.read_text())
		self.addCleanup(os.kill, program, signal.SIGTERM)
		self.supervisor.stop_actions()
		self._wait_for_exit()
		self.assertTrue(is_running(program, timeout_ms=500))
		self._assert_nothing_active_or_reported()

	def test_stop_spares_an_open_menu(self):
		self.behavior = 'browse'
		results = []
		self.supervisor.show(REQUEST, results.append)
		self._show('hang_in_action')
		self.supervisor.stop_actions()
		self.wait_until(lambda: not self.supervisor.active_action_count)
		self.assertEqual([], results)
		self._wait_for_exit()
		self.assertEqual([MenuCancelled()], results)

	def test_cancelling_the_menus_spares_a_running_action(self):
		self._show('hang_in_action')
		self.behavior = 'browse'
		results = []
		self.supervisor.show(REQUEST, results.append)
		self.supervisor.cancel_menus()
		self.assertEqual([MenuCancelled()], results)
		self.wait_until(
			lambda: len(self.supervisor.findChildren(QProcess)) == 1
		)
		self.assertEqual(1, self.supervisor.active_action_count)

	def test_close_ends_every_helper_soon(self):
		results = []
		for behavior in ('hang_before_menu', 'browse'):
			self.behavior = behavior
			self.supervisor.show(REQUEST, results.append)
		self._show('hang_in_action')
		processes = self.supervisor.findChildren(QProcess)
		start = monotonic()
		self.supervisor.close()
		self.assertLess(monotonic() - start, 4)
		self.assertEqual([MenuCancelled()] * 2, results)
		self.assertEqual(
			[QProcess.NotRunning] * 3, [p.state() for p in processes]
		)
		self._assert_nothing_active_or_reported()

	def test_close_does_not_wait_for_a_process_that_cannot_be_killed(self):
		self._show('hang_in_action')
		start = monotonic()
		with patch.object(QProcess, 'kill'):
			self.supervisor.close()
		self.assertLess(monotonic() - start, 4)

	def test_real_menus(self):
		run_real_actions(self, self.file)

	def _assert_nothing_active_or_reported(self):
		self.assertEqual(0, self.supervisor.active_action_count)
		self.supervisor.report_failures()
		self.assertEqual([], self.reports)
