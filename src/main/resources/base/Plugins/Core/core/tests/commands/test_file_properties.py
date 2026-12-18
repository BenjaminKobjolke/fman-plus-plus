"""Tests for the file properties commands: Windows fallback and Mac Get Info."""

import importlib
import sys
from unittest import TestCase, skipUnless
from unittest.mock import patch

from core.commands import file_properties
from core.tests.commands import FakePane
from fman import PLATFORM, links


@skipUnless(PLATFORM == 'Windows', 'Windows shell command')
class ShowExplorerPropertiesFallbackTest(TestCase):
	def test_import_error_alert_names_module_and_issue_link(self):
		with patch.dict(sys.modules, {'core.commands.explorer_properties': None}):
			module = importlib.reload(file_properties)
		self.addCleanup(importlib.reload, module)
		with patch('core.commands.file_properties.show_alert') as show_alert:
			module.ShowExplorerProperties(FakePane())()
		message = show_alert.call_args.args[0]
		self.assertIn('core.commands.explorer_properties', message)
		self.assertIn(links.ISSUES, message)


@skipUnless(PLATFORM == 'Mac', 'Finder information window')
class GetInfoTest(TestCase):
	def _run(self, returncode, stderr=b''):
		pane = FakePane(url='file:///tmp/a.txt')
		pane.get_selected_files = lambda: []
		with patch('core.commands.file_properties.Popen') as popen, \
				patch('core.commands.file_properties.show_alert') as show_alert:
			process = popen.return_value
			process.communicate.return_value = (b'', stderr)
			process.returncode = returncode
			file_properties.GetInfo(pane)()
		self.assertEqual(['osascript', '-', '/tmp/a.txt'], popen.call_args.args[0])
		return show_alert

	def test_success_shows_no_alert(self):
		self._run(0).assert_not_called()

	def test_refused_apple_event_explains_the_automation_permission(self):
		show_alert = self._run(
			1, b'execution error: Not authorized to send Apple events '
			b'to Finder. (-1743)'
		)
		message = show_alert.call_args.args[0]
		self.assertIn('Automation', message)
		self.assertIn('-1743', message)

	def test_other_failures_are_not_blamed_on_the_permission(self):
		show_alert = self._run(
			1, b"execution error: Finder got an error: Can't get file. (-1728)"
		)
		message = show_alert.call_args.args[0]
		self.assertNotIn('Automation', message)
		self.assertIn('-1728', message)
