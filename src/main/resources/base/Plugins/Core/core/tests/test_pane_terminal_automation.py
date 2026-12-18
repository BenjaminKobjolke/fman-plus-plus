"""Windows and macOS integration tests for terminal input and scripting readout."""
import sys
import time
import unittest
from shutil import which
from unittest.mock import patch

import psutil
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from core.pane_terminal.view import PaneTerminalView
from fman.impl.scripting.automation import AutomationActions
from fman.url import as_url


@unittest.skipUnless(
	sys.platform in ('win32', 'darwin'),
	'Requires a real Windows ConPTY or macOS pseudo-terminal'
)
class PaneTerminalAutomationIntegrationTest(unittest.TestCase):

	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.pane = _Pane()
		self.view = PaneTerminalView(
			self.pane, as_url(self._fixture_path()),
			'#101010', '#eeeeee', self.pane.unmount_widget,
		)
		self.pane.mount_widget(self.view)
		self.view.resize(800, 500)
		self.view.show()
		self.view.activateWindow()
		self.view.setFocus()
		self.app.processEvents()
		self.actions = AutomationActions(self.view, None)
		self._pane_patch = patch(
			'fman.impl.scripting.automation.get_pane', return_value=self.pane
		)
		self._pane_patch.start()
		self.addCleanup(self._pane_patch.stop)
		self.addCleanup(self._close_shell)

	@staticmethod
	def _fixture_path():
		from tempfile import gettempdir
		return gettempdir()

	def _close_shell(self):
		pid = self.view.session.pid
		if self.pane.get_mounted_widget() is self.view:
			self.view.close_terminal(follow=False)
		self.view.close()
		try:
			psutil.Process(pid).wait(timeout=5)
		except psutil.NoSuchProcess:
			pass
		except psutil.TimeoutExpired:
			process = psutil.Process(pid)
			process.kill()
			process.wait(timeout=2)

	def _wait_for(self, predicate, message):
		deadline = time.monotonic() + 10
		while time.monotonic() < deadline:
			self.app.processEvents()
			if predicate():
				return
			QTest.qWait(20)
		self.fail(message)

	def _viewer(self):
		return self.actions.get_viewer(0)

	def _wait_for_prompt(self):
		self._wait_for(
			lambda: any(row.strip() for row in self.view.terminal_state().rows),
			'The terminal prompt did not render.',
		)

	def test_qt_input_is_read_back_and_shift_f9_restores_file_list(self):
		self._wait_for_prompt()
		# Split so the echoed command line is not itself the marker row.
		if sys.platform == 'darwin':
			command = "echo FMAN-PANE-''OUTPUT"
		elif which('pwsh.exe'):
			command = "echo ('FMAN-PANE-' + 'OUTPUT')"
		else:
			command = 'echo FMAN-PANE-^OUTPUT'
		self.actions.type_text(command)
		self.actions.send_keys(['Return'])

		self._wait_for(
			lambda: 'FMAN-PANE-OUTPUT' in self._viewer()['terminal']['rows'],
			'The terminal did not render the standalone output marker.',
		)
		rows = self._viewer()['terminal']['rows']
		self.assertIn('FMAN-PANE-OUTPUT', rows)

		with patch(
			'core.pane_terminal.view.pane_command_for',
			side_effect=lambda _pane, event: (
				'toggle_terminal_in_pane'
				if event.key == Qt.Key_F9
				and event.modifiers & Qt.ShiftModifier
				else None
			),
		):
			self.actions.key_down('Shift')
			self.actions.send_keys(['F9'])
			self.actions.key_up('Shift')
			self.app.processEvents()

		self.assertIsNone(self.pane.get_mounted_widget())
		self.assertIsNone(self._viewer())

	def test_shell_exit_unmounts_terminal_and_restores_file_list(self):
		self._wait_for_prompt()
		pid = self.view.session.pid
		self.actions.type_text('exit')
		self.actions.send_keys(['Return'])
		self._wait_for(
			lambda: not psutil.pid_exists(pid),
			'The shell did not exit after the exit command.',
		)
		self._wait_for(
			lambda: self.pane.get_mounted_widget() is None,
			'The pane terminal stayed mounted after its shell exited '
			'(reader alive: %s, closing: %s).' % (
				self.view.session._reader.is_alive(), self.view._closing,
			),
		)
		self.assertIsNone(self._viewer())


class _Pane:
	def __init__(self):
		self._mounted = None

	def get_path(self):
		return PaneTerminalAutomationIntegrationTest._fixture_path()

	def get_mounted_widget(self):
		return self._mounted

	def get_viewer_commands(self):
		return ['Shift+F9']

	def mount_widget(self, widget):
		self._mounted = widget

	def unmount_widget(self):
		if self._mounted is not None:
			self._mounted.hide()
		self._mounted = None

	def run_command(self, _command):
		self._mounted.close_terminal(follow=False)
