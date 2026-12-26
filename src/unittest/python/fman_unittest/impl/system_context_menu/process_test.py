"""Real helper processes on the private channel; owns a Qt application."""

from fbs_runtime.platform import is_windows
from fman.impl.context_menu_entries import Submenu
from fman.impl.system_context_menu import HELPER_ARG, protocol
from fman.impl.system_context_menu.models import ActionSelected, \
	FailureStage, MenuCancelled, MenuEntry, MenuFailed, MenuRequest, \
	Modifiers, ShellInvoked, ShellTarget, TargetKind
from fman.impl.system_context_menu.process import HelperCommand, \
	HelperSession, get_helper_command
from fman.impl.system_context_menu.targets import MAX_TARGET_COUNT
from fman_unittest.impl.system_context_menu.helper_process_case import \
	HelperProcessCase, REQUEST, stand_in_command
from fman_unittest.impl.system_context_menu.helper_stand_in import \
	ACCESS_VIOLATION, LONG_PATH
from functools import partial
from os.path import exists, join
from PyQt5.QtCore import QEventLoop, QProcess
from PyQt5.QtNetwork import QLocalSocket
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import ctypes
import os
import sys


class HelperCommandTest(TestCase):
	def test_frozen_app_starts_itself(self):
		with patch('fman.impl.system_context_menu.process.is_frozen',
			return_value=True):
			self.assertEqual(
				HelperCommand(sys.executable, (HELPER_ARG, 'channel')),
				get_helper_command('channel')
			)

	def test_development_starts_the_entry_point(self):
		command = get_helper_command('channel')
		self.assertEqual(sys.executable, command.program)
		script, *args = command.arguments
		self.assertTrue(exists(script))
		self.assertEqual('main.py', script.rsplit(os.sep, 1)[-1])
		self.assertEqual([HELPER_ARG, 'channel'], args)


@skipUnless(is_windows(), 'The Windows context menu needs Windows')
class HelperSessionTest(HelperProcessCase):
	def test_accepts_action_inside_the_request_tree(self):
		request = MenuRequest(REQUEST.target, (
			Submenu('Colour', (Submenu('More', (MenuEntry('Green', '', 1),)),)),
		), REQUEST.position, REQUEST.modifiers)
		self.assertEqual([ActionSelected(1)], self._run_command(
			partial(stand_in_command, 'select_first'), request=request
		))
		self.assertEqual([MenuFailed(FailureStage.MENU)], self._run_command(
			partial(stand_in_command, 'unknown_id'), request=request
		))

	def test_result_and_exit(self):
		for behavior, expected in (
			('select', ActionSelected(2)), ('cancel', MenuCancelled()),
			('shell', ShellInvoked())
		):
			with self.subTest(behavior=behavior):
				self.assertEqual([expected], self._run(behavior))
				self.assertEqual(0, self.process.exitCode())

	def test_refuses_ids_that_the_menu_did_not_hand_out(self):
		for behavior in ('unknown_id', 'separator_id'):
			with self.subTest(behavior=behavior):
				self.assertEqual(
					[MenuFailed(FailureStage.MENU)], self._run(behavior)
				)

	def test_first_result_counts_and_later_messages_are_ignored(self):
		for behavior in ('duplicate', 'result_then_garbage'):
			with self.subTest(behavior=behavior):
				self.assertEqual(
					[MenuCancelled()], self._run(behavior, wait_for_exit=False)
				)

	def test_oversized_message_ends_the_helper(self):
		self.assertEqual(
			[MenuFailed(FailureStage.MENU)], self._run('oversized')
		)

	def test_disconnect_after_a_partial_message_ends_the_helper(self):
		result, = self._run('partial')
		self.assertEqual(FailureStage.MENU, result.stage)

	def test_wrong_token_receives_no_request(self):
		self.assertEqual(
			[MenuFailed(FailureStage.STARTUP, 1)], self._run('bad_token')
		)

	def test_crash_reports_its_stage_and_exit_code(self):
		for behavior, stage in (
			('crash_at_start', FailureStage.STARTUP),
			('crash_in_menu', FailureStage.MENU),
			('crash_in_native_call', FailureStage.MENU)
		):
			with self.subTest(behavior=behavior):
				result, = self._run(behavior)
				self.assertEqual(stage, result.stage)
				self.assertEqual(
					ACCESS_VIOLATION, result.exit_code & 0xFFFFFFFF
				)

	def test_largest_selection_arrives_complete(self):
		target = ShellTarget(TargetKind.ITEMS, (LONG_PATH,) * MAX_TARGET_COUNT)
		self.assertEqual(
			[ActionSelected(MAX_TARGET_COUNT)],
			self._run_command(
				partial(stand_in_command, 'count_long_names'),
				request=MenuRequest(
					target, (MenuEntry('Cut', '', MAX_TARGET_COUNT),),
					(0, 0), Modifiers.NONE
				)
			)
		)

	def test_missing_executable(self):
		self.assertEqual(
			[MenuFailed(FailureStage.STARTUP)],
			self._run_command(
				lambda channel: HelperCommand('C:\\missing\\fman.exe', ())
			)
		)

	def test_request_too_large_starts_no_helper(self):
		commands = []
		with patch.object(protocol, 'MAX_REQUEST_BYTES', 10):
			result = self._run_command(commands.append)
		self.assertEqual([MenuFailed(FailureStage.STARTUP)], result)
		self.assertEqual([], commands)

	def test_stranger_is_dropped_and_the_helper_still_served(self):
		stranger = QLocalSocket()
		self.addCleanup(stranger.abort)
		def command(channel):
			stranger.connectToServer(channel)
			stranger.write(protocol.encode_hello('guess'))
			return stand_in_command('select', channel)
		self.assertEqual([ActionSelected(2)], self._run_command(command))
		self.assertEqual(QLocalSocket.UnconnectedState, stranger.state())
		self.assertEqual(0, stranger.bytesAvailable())

	def test_real_entry_point_shows_a_menu_without_starting_fman(self):
		with TemporaryDirectory() as directory:
			profile = join(directory, 'profile')
			for script in (_ON_HIDDEN_DESKTOP, _WITHOUT_STREAMS):
				def command(channel, script=script):
					command = get_helper_command(channel)
					return HelperCommand(
						command.program, ('-c', script) + command.arguments
					)
				with self.subTest(script=script), \
					patch.dict(os.environ, FMAN_DATA_DIRECTORY=profile):
					self.assertEqual(
						[MenuCancelled()], self._run_command(command)
					)
					self.assertEqual(0, self.process.exitCode())
					self.assertFalse(exists(profile))

	def test_only_the_helper_may_take_the_keyboard_from_fman(self):
		with patch.object(
			ctypes.windll.user32, 'AllowSetForegroundWindow'
		) as allow, patch.object(HelperSession, '_action_ids', range(2 ** 32)):
			result, = self._run('process_id')
		(process_id,), = [call.args for call in allow.call_args_list]
		self.assertEqual(result.action_id, process_id.value)

	def test_channels_and_tokens_are_fresh(self):
		sessions = HelperSession(REQUEST), HelperSession(REQUEST)
		self.assertEqual(2, len({s._channel for s in sessions}))
		self.assertEqual(2, len({s._token for s in sessions}))

	def _run(self, behavior, wait_for_exit=True):
		return self._run_command(
			partial(stand_in_command, behavior), wait_for_exit
		)

	def _run_command(self, command, wait_for_exit=True, request=REQUEST):
		session = HelperSession(request, command)
		self.process = session.findChild(QProcess)
		self.addCleanup(self._end, session, self.process)
		results = []
		session.finished.connect(results.append)
		session.start()
		self.wait_until(lambda: results)
		if wait_for_exit:
			self.wait_until(
				lambda: self.process.state() == QProcess.NotRunning
			)
		# Deliver anything that would wrongly report a second result.
		self.app.processEvents(QEventLoop.AllEvents, 100)
		return results

	def _end(self, session, process):
		process.kill()
		process.waitForFinished(5000)
		session.deleteLater()


_ON_HIDDEN_DESKTOP = '''
from fman_unittest.impl.system_context_menu.hidden_desktop import \\
	cancel_next_menu
from runpy import run_path
import sys
cancel_next_menu()
del sys.argv[0]
run_path(sys.argv[0], run_name='__main__')
'''
_WITHOUT_STREAMS = '''
import sys
sys.stdin = sys.stdout = sys.stderr = None
''' + _ON_HIDDEN_DESKTOP
