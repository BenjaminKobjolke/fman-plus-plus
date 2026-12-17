import sys
import threading
import unittest
from unittest import skipUnless
from unittest.mock import patch

from core.pane_terminal import conpty, keys, session


class TerminalKeysTest(unittest.TestCase):

	def test_navigation_and_function_keys(self):
		sequences = {
			'Up': '\x1b[A', 'Down': '\x1b[B', 'Right': '\x1b[C',
			'Left': '\x1b[D', 'Home': '\x1b[H', 'End': '\x1b[F',
			'PageUp': '\x1b[5~', 'PageDown': '\x1b[6~',
			'Insert': '\x1b[2~', 'Delete': '\x1b[3~',
			'F1': '\x1bOP', 'F2': '\x1bOQ', 'F3': '\x1bOR',
			'F4': '\x1bOS', 'F5': '\x1b[15~', 'F6': '\x1b[17~',
			'F7': '\x1b[18~', 'F8': '\x1b[19~', 'F9': '\x1b[20~',
			'F10': '\x1b[21~', 'F11': '\x1b[23~', 'F12': '\x1b[24~',
		}
		for key, expected in sequences.items():
			with self.subTest(key=key):
				self.assertEqual(keys.vt_sequence(key, 0), expected.encode())

	def test_text_and_modifiers(self):
		self.assertEqual(keys.vt_sequence('Enter', 0), b'\r')
		self.assertEqual(keys.vt_sequence('Backspace', 0), b'\x7f')
		self.assertEqual(keys.vt_sequence('Tab', 0), b'\t')
		self.assertEqual(keys.vt_sequence('Escape', 0), b'\x1b')
		self.assertEqual(keys.vt_sequence('C', keys.CTRL), b'\x03')
		self.assertEqual(keys.vt_sequence('A', keys.CTRL), b'\x01')
		self.assertEqual(keys.vt_sequence('X', keys.ALT), b'\x1bx')
		self.assertEqual(keys.vt_sequence('', 0, 'hé'), 'hé'.encode('utf-8'))
		self.assertEqual(keys.vt_sequence('Up', keys.CTRL), b'\x1b[1;5A')


class TerminalSessionHelpersTest(unittest.TestCase):
	def test_pane_powershell_uses_chosen_plain_shell(self):
		paths = {
			'powershell.exe': r'C:\Windows\System32\powershell.exe',
			'pwsh.exe': r'C:\Program Files\PowerShell\7\pwsh.exe',
		}
		find = paths.get
		self.assertIsNone(session.pane_powershell({
			'args': [r'C:\Windows\System32\cmd.exe', '/k', 'pushd', '{curr_dir}']
		}, find))
		self.assertEqual(session.pane_powershell({'args': ['powershell.exe']}, find),
			paths['powershell.exe'])
		for terminal in (
			{'args': ['pwsh.exe']}, {'args': ['wt.exe', '-d', '{curr_dir}']},
			{'args': [r'C:\Program Files\ConEmu\ConEmu64.exe']}, {},
		):
			with self.subTest(terminal=terminal):
				self.assertEqual(
					session.pane_powershell(terminal, find), paths['pwsh.exe'])

	def test_pane_powershell_returns_none_when_pwsh_is_missing(self):
		self.assertIsNone(
			session.pane_powershell({'args': ['pwsh.exe']}, lambda _: None))

	def test_follow_target_requires_existing_different_directory(self):
		self.assertEqual(
			session.follow_target(
				'file:///work/current', '/work/parent', lambda _: True
			),
			'file:///work/parent',
		)
		self.assertIsNone(session.follow_target(
			'file:///work/current', '', lambda _: True))
		self.assertIsNone(session.follow_target(
			'file:///work/current', '/missing', lambda _: False))
		self.assertIsNone(session.follow_target(
			'file:///work/current', '/work/current', lambda _: True))

	def test_follow_target_compares_case_insensitively_on_windows(self):
		with patch.object(session, 'PLATFORM', 'Windows'):
			self.assertIsNone(session.follow_target(
				'file:///C:/Work', 'c:\\work', lambda _: True))

	def test_pwsh_shell_sets_cwd_and_updates_process_cwd_from_prompt(self):
		argv, cwd = session.shell_command(r'C:\work', r'C:\pwsh.exe')
		self.assertEqual(argv[:2], [r'C:\pwsh.exe', '-NoExit'])
		self.assertEqual(argv[2], '-Command')
		self.assertIn('[Environment]::CurrentDirectory', argv[3])
		self.assertEqual(cwd, r'C:\work')

	def test_cmd_shell_uses_cwd_for_local_path(self):
		self.assertEqual(
			session.shell_command(r'C:\work', None),
			(['cmd.exe'], r'C:\work'),
		)

	def test_cmd_shell_pushes_unc_path(self):
		self.assertEqual(
			session.shell_command(r'\\server\share', None),
			(['cmd.exe', '/k', 'pushd', '"\\\\server\\share"'], None),
		)


@skipUnless(sys.platform == 'win32', 'ConPTY is available on Windows 10 1809+')
class ConPtyTest(unittest.TestCase):

	def test_reads_output_from_child_process(self):
		marker = b'fman-conpty-marker'
		console = conpty.PseudoConsole(
			['cmd.exe', '/c', 'echo ' + marker.decode('ascii')], None, 80, 24
		)
		output = bytearray()
		found = threading.Event()

		def read_output():
			while True:
				chunk = console.read(4096)
				if not chunk:
					break
				output.extend(chunk)
				if marker in output:
					found.set()

		reader = threading.Thread(target=read_output)
		reader.start()
		try:
			self.assertTrue(found.wait(10), 'ConPTY output reader timed out')
			self.assertIn(marker, bytes(output))
		finally:
			if not found.is_set():
				console.terminate_process()
			console.close()
			reader.join(timeout=2)

