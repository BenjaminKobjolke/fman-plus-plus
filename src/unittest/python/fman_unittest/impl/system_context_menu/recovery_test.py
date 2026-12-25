"""Real helpers that hang or crash; owns a Qt application."""

from fbs_runtime.platform import is_windows
from fman.impl.app_error_report import AppErrorReporter
from fman.impl.console_log import ConsoleLog
from fman.impl.plugins.error import PluginErrorHandler
from fman.impl.system_context_menu import process
from fman.impl.system_context_menu.models import FailureStage, \
	MenuCancelled, MenuFailed, ShellInvoked
from fman.impl.system_context_menu.process import HelperCommand, \
	HelperSession
from fman.impl.system_context_menu.recovery import HelperSupervisor
from fman_unittest.impl.system_context_menu.helper_process_case import \
	HelperProcessCase, REQUEST, SupervisorCase, is_running
from functools import partial
from PyQt5.QtCore import QProcess, QTimer
from time import monotonic, sleep
from unittest import skipUnless
from unittest.mock import MagicMock, patch

import ctypes

HUNG = MenuFailed(FailureStage.MENU, timed_out=True)


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class HelperSupervisorTest(SupervisorCase):
	def test_hanging_call_ends_only_the_helper(self):
		gaps = []
		last = monotonic()
		def beat():
			nonlocal last
			gaps.append(monotonic() - last)
			last = monotonic()
		heartbeat = QTimer()
		heartbeat.timeout.connect(beat)
		heartbeat.start(20)
		with patch.object(
			ctypes.windll.user32, 'AllowSetForegroundWindow'
		) as allow:
			self.assertEqual(HUNG, self._show('hang_in_call'))
		self.assertGreater(len(gaps), 50)
		self.assertLess(max(gaps), 1)
		self._wait_for_exit()
		self.assertFalse(is_running(allow.call_args.args[0].value))
		self.assertTrue(self.supervisor.is_available)
		self.assertEqual(MenuCancelled(), self._show('cancel'))

	def test_helper_that_never_shows_its_menu(self):
		for behavior, stage in (
			('hang_at_start', FailureStage.STARTUP),
			('hang_before_menu', FailureStage.MENU)
		):
			with self.subTest(behavior=behavior):
				self.assertEqual(
					MenuFailed(stage, timed_out=True), self._show(behavior)
				)
				self._wait_for_exit()

	def test_neither_the_user_nor_several_slow_calls_time_out(self):
		for behavior in ('browse', 'slow_calls'):
			with self.subTest(behavior=behavior):
				self.assertEqual(MenuCancelled(), self._show(behavior))

	def test_helper_that_hangs_after_its_result_is_ended(self):
		self.assertEqual(MenuCancelled(), self._show('cancel_and_hang'))
		self._wait_for_exit()
		self.supervisor.report_failures()
		self.assertEqual([], self.reports)

	def test_does_not_wait_for_a_process_that_cannot_be_killed(self):
		with patch.object(QProcess, 'kill'):
			self.assertEqual(HUNG, self._show('hang_in_call'))

	def test_crash_disables_the_windows_menu_and_is_reported_once(self):
		result = self._show('crash_in_call')
		self.assertTrue(result.is_crash)
		self.assertFalse(self.supervisor.is_available)
		self._wait_for_exit()
		self.assertEqual([], self.reports)
		for _ in range(2):
			self.supervisor.report_failures()
		(message, error), = self.reports
		self.assertIn('until you restart', message)
		self.assertEqual(
			'The helper failed (stage: menu, exit code: 0xC0000005)', str(error)
		)

	def test_crash_after_the_result_keeps_the_result(self):
		self.assertEqual(MenuCancelled(), self._show('cancel_and_crash'))
		self.wait_until(lambda: not self.supervisor.is_available)
		self.supervisor.report_failures()
		(_, error), = self.reports
		self.assertIn('stage: cleanup, exit code: 0xC0000005', str(error))

	def test_crash_is_noticed_when_fman_reads_the_result_later(self):
		authenticate = HelperSession._authenticate
		def authenticate_and_stall(*args):
			authenticate(*args)
			args[0]._socket.waitForBytesWritten(1000)
			# Without events, so that the process ends before its last message
			# has been read.
			args[0]._process.waitForFinished(5000)
		with patch.object(
			HelperSession, '_authenticate', authenticate_and_stall
		):
			self.assertEqual(MenuCancelled(), self._show('cancel_and_crash'))
		self._wait_for_exit()
		self.assertFalse(self.supervisor.is_available)

	def test_same_failure_is_reported_once(self):
		for _ in range(2):
			self.assertEqual(
				MenuFailed(FailureStage.MENU), self._show('fail')
			)
			self.supervisor.report_failures()
		self.assertEqual(1, len(self.reports))
		self.assertTrue(self.supervisor.is_available)

	def test_normal_outcomes_are_not_reported(self):
		for behavior in ('cancel', 'select', 'shell'):
			self._show(behavior)
			self._wait_for_exit()
		self.supervisor.report_failures()
		self.assertEqual([], self.reports)

	def test_report_holds_no_paths_or_captions(self):
		reporter = AppErrorReporter('https://example.invalid', '1.0', {})
		handler = PluginErrorHandler(
			MagicMock(), ConsoleLog(), app_error_reporter=reporter
		)
		window = MagicMock()
		handler.on_main_window_shown(window)
		supervisor = HelperSupervisor(
			handler.report, lambda _: HelperCommand('C:\\missing\\fman.exe', ())
		)
		results = []
		supervisor.show(REQUEST, results.append)
		self.wait_until(lambda: results)
		with patch.object(
			reporter, 'create_report', wraps=reporter.create_report
		) as create, patch('sys.__stderr__', None):
			supervisor.report_failures()
		report = reporter.create_report(*create.call_args.args)
		self.assertEqual('ContextMenuError', report['exception_type'])
		self.assertEqual(
			'The helper failed (stage: startup)', report['message']
		)
		shown = window.show_alert.call_args.args[0]
		for text in (shown, report['stack']):
			for private in ('%25', 'Cut', 'missing'):
				self.assertNotIn(private, text)

	def test_failed_action_is_reported_and_keeps_the_windows_menu(self):
		self.assertEqual(ShellInvoked(), self._show('fail_in_action'))
		self._wait_for_exit()
		self.assertTrue(self.supervisor.is_available)
		self.supervisor.report_failures()
		(message, error), = self.reports
		self.assertIn('may not have finished', message)
		self.assertIn('stage: invocation, exit code: 0x00000001', str(error))

	def test_crashed_action_disables_the_windows_menu(self):
		self.assertEqual(ShellInvoked(), self._show('crash_in_action'))
		self._wait_for_exit()
		self.assertFalse(self.supervisor.is_available)
		self.supervisor.report_failures()
		(message, error), = self.reports
		self.assertIn('may not have finished', message)
		self.assertIn('until you restart', message)
		self.assertIn('stage: invocation, exit code: 0xC0000005', str(error))


class DeadlineTest(HelperProcessCase):
	def test_time_in_which_fman_was_stuck_does_not_count(self):
		with patch.object(process, '_TICK_MS', 20):
			deadline = process.Deadline()
		expired = []
		deadline.expired.connect(partial(expired.append, True))
		deadline.arm()
		sleep(.5)
		self.app.processEvents()
		self.assertEqual([], expired)
		self.wait_until(lambda: expired)
		self.assertFalse(deadline.isActive())
