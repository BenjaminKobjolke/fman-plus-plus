"""What the tests that start real helper processes share."""

from fman.impl.system_context_menu.models import MenuEntry, MenuRequest, \
	Modifiers, ShellTarget, TargetKind
from fman.impl.system_context_menu.process import HelperCommand, \
	HelperSession
from fman.impl.system_context_menu.recovery import HelperSupervisor
from os.path import dirname, join
from PyQt5.QtCore import QCoreApplication, QEventLoop, QProcess, QTimer
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

import ctypes
import os
import sys

REQUEST = MenuRequest(
	ShellTarget(TargetKind.ITEMS, ('C:\\ä 日本 %25.txt',)),
	(MenuEntry('Cut', '', 1), MenuEntry('Copy', '', 2), MenuEntry('-', '', None)),
	(0, 0), Modifiers.NONE
)
TIMEOUT_SECONDS = 30
_SYNCHRONIZE = 0x100000


def stand_in_command(behavior, channel):
	script = join(dirname(__file__), 'helper_stand_in.py')
	return HelperCommand(sys.executable, (script, behavior, channel))


def is_running(process_id, timeout_ms=5000):
	kernel32 = ctypes.windll.kernel32
	kernel32.OpenProcess.restype = ctypes.c_void_p
	handle = ctypes.c_void_p(
		kernel32.OpenProcess(_SYNCHRONIZE, False, process_id)
	)
	if not handle:
		return False
	try:
		return kernel32.WaitForSingleObject(handle, timeout_ms) != 0
	finally:
		kernel32.CloseHandle(handle)


class HelperProcessCase(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QCoreApplication.instance() or QCoreApplication([])

	def setUp(self):
		environment = patch.dict(
			os.environ, PYTHONPATH=os.pathsep.join(filter(None, sys.path))
		)
		environment.start()
		self.addCleanup(environment.stop)

	def wait_until(self, condition):
		deadline = monotonic() + TIMEOUT_SECONDS
		# Wakes the loop below, which may handle the awaited event and wait on.
		wake_up = QTimer()
		wake_up.start(10)
		while not condition():
			if monotonic() > deadline:
				self.fail('Timed out')
			self.app.processEvents(
				QEventLoop.AllEvents | QEventLoop.WaitForMoreEvents
			)


class SupervisorCase(HelperProcessCase):
	def setUp(self):
		super().setUp()
		self.behavior = None
		self.reports = []
		self.supervisor = HelperSupervisor(
			lambda *args: self.reports.append(args), self._get_command
		)
		self.addCleanup(self._kill_helpers)

	def _get_command(self, channel):
		return stand_in_command(self.behavior, channel)

	def _show(self, behavior):
		self.behavior = behavior
		results = []
		self.supervisor.show(REQUEST, results.append)
		self.wait_until(lambda: results)
		result, = results
		return result

	def _wait_for_exit(self):
		self.wait_until(
			lambda: not self.supervisor.findChildren(HelperSession)
		)

	def _kill_helpers(self):
		for helper in self.supervisor.findChildren(QProcess):
			helper.kill()
			helper.waitForFinished(5000)
