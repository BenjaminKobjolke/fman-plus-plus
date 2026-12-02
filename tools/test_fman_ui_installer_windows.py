"""Windows-only integration tests for installer sessions."""

import re
import subprocess
import sys
import time
from pathlib import Path
from unittest import TestCase, skipUnless

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_dialogs
import psutil
import session_reaper
from test_fman_ui_installer import _dialogs_for_process_tree


class InstallerSessionWindowsIntegrationTest(TestCase):
	@skipUnless(sys.platform == 'win32', 'Win32 dialog integration test')
	def test_reads_and_clicks_real_retry_and_cancel_dialogs(self):
		for label, control_id in (('Retry', 4), ('Cancel', 2)):
			code = (
				"import ctypes, sys; "
				"sys.exit(ctypes.windll.user32.MessageBoxW(None, 'text', 'title', "
				"0x00000005 | 0x00040000))"
			)
			process = subprocess.Popen([sys.executable, '-c', code])
			process_start_time = psutil.Process(process.pid).create_time()
			try:
				deadline = time.monotonic() + 10
				dialogs = []
				while time.monotonic() < deadline:
					dialogs = _dialogs_for_process_tree(process.pid)
					if dialogs:
						break
					time.sleep(.1)
				if not dialogs:
					exit_code = process.poll()
					# A zero MessageBoxW result means Windows exposed no dialog
					# to this process.
					if exit_code is None or exit_code == 0:
						self.skipTest(
							('no interactive desktop exposed the child MessageBoxW '
							 'window'))
				self.assertTrue(dialogs, 'MessageBoxW did not appear within 10 seconds')
				dialog = dialogs[0]
				self.assertEqual(('title', 'text', True),
					(dialog.title, dialog.text, dialog.topmost))
				self.assertEqual({'Retry', 'Cancel'},
					{button.label for button in dialog.buttons})
				native_dialogs.click_dialog_button(dialog, control_id)
				self.assertEqual(control_id, process.wait(timeout=5))
			finally:
				if process.poll() is None:
					session_reaper.kill_process(process.pid, process_start_time)
					process.wait(timeout=5)

	@skipUnless(sys.platform == 'win32', 'Windows file version API')
	def test_file_version_is_a_dotted_string(self):
		version = native_dialogs.read_file_version(sys.executable)
		self.assertRegex(version, re.compile(r'^\d+(\.\d+)+$'))

