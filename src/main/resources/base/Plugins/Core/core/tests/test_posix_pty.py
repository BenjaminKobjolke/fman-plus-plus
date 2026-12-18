"""The POSIX pseudo-terminal behind the pane terminal on macOS."""
from fman import PLATFORM
from tempfile import TemporaryDirectory
from unittest import TestCase, skipIf

import os
import time

if PLATFORM != 'Windows':
	from core.pane_terminal.posix_pty import PseudoConsole


def _read_until(console, needle, timeout=5):
	output = b''
	deadline = time.monotonic() + timeout
	while needle not in output and time.monotonic() < deadline:
		chunk = console.read(4096)
		if not chunk:
			break
		output += chunk
	return output


@skipIf(PLATFORM == 'Windows', 'Windows uses ConPTY')
class PosixPseudoConsoleTest(TestCase):
	def setUp(self):
		self._dir = TemporaryDirectory()
		self.cwd = os.path.realpath(self._dir.name)

	def tearDown(self):
		self._dir.cleanup()

	def _start(self, script, cols=80, rows=24):
		console = PseudoConsole(['/bin/sh', '-c', script], self.cwd, cols, rows)
		self.addCleanup(console.close)
		self.addCleanup(console.terminate_process)
		return console

	def test_runs_in_cwd_on_a_terminal_of_the_given_size(self):
		console = self._start('pwd; stty size; test -t 0 && echo tty', 100, 30)
		output = _read_until(console, b'tty')
		self.assertIn(self.cwd.encode(), output)
		self.assertIn(b'30 100', output)
		self.assertIn(b'tty', output)

	def test_input_reaches_the_shell(self):
		console = self._start('read line; echo "got:$line"')
		console.write(b'hello\r')
		self.assertIn(b'got:hello', _read_until(console, b'got:hello'))

	def test_ctrl_c_interrupts_the_foreground_program(self):
		# A controlling terminal is what turns ^C into SIGINT.
		console = self._start('echo ready; sleep 10; echo finished')
		_read_until(console, b'ready')
		start = time.monotonic()
		console.write(b'\x03')
		# Reading to the end matters: macOS keeps a closing terminal's
		# process alive until its output has been read.
		output = _read_until(console, b'never', timeout=5)
		self.assertTrue(console.wait(1000))
		self.assertLess(time.monotonic() - start, 5)
		self.assertNotIn(b'finished', output)

	def test_resize_is_seen_by_the_program(self):
		console = self._start('echo ready; read _; stty size')
		_read_until(console, b'ready')
		console.resize(120, 40)
		console.write(b'\r')
		self.assertIn(b'40 120', _read_until(console, b'40 120'))

	def test_wait_reports_exit_and_read_ends(self):
		console = self._start('exit 0')
		self.assertTrue(console.wait(5000))
		_read_until(console, b'never')
		console.close()
		self.assertEqual(b'', console.read(4096))

	def test_wait_times_out_while_running(self):
		console = self._start('sleep 10')
		self.assertFalse(console.wait(50))

	def test_terminate_and_close_are_idempotent(self):
		console = self._start('sleep 10')
		console.terminate_process()
		self.assertTrue(console.wait(5000))
		console.terminate_process()
		console.close()
		console.close()

	def test_close_unblocks_a_waiting_reader(self):
		import threading
		console = self._start('sleep 10')
		result = []
		reader = threading.Thread(target=lambda: result.append(console.read(10)))
		reader.start()
		time.sleep(0.2)
		console.close()
		reader.join(2)
		self.assertFalse(reader.is_alive())
		self.assertEqual([b''], result)

	def test_close_after_exit_leaves_no_zombie(self):
		# TerminalSession closes on EOF without waiting for the shell.
		console = self._start('exit 0')
		_read_until(console, b'never')
		console.close()
		self._assert_reaped(console.pid)

	def test_close_while_running_hangs_up_and_reaps_the_shell(self):
		console = self._start('echo ready; sleep 10')
		_read_until(console, b'ready')
		console.close()
		self._assert_reaped(console.pid)

	def _assert_reaped(self, pid):
		deadline = time.monotonic() + 5
		while time.monotonic() < deadline:
			try:
				os.kill(pid, 0)
			except ProcessLookupError:
				return
			time.sleep(0.02)
		self.fail('Process %d was not reaped.' % pid)

	def test_large_write_does_not_block_the_caller(self):
		# A paste of many lines while the session's reader thread drains the
		# output, as in the pane: once the input queue and the echo fill up,
		# a writer holding the reader's lock deadlocked the GUI thread.
		import threading
		console = self._start('cat')
		received = []
		def drain():
			while True:
				chunk = console.read(4096)
				if not chunk:
					return
				received.append(len(chunk))
		threading.Thread(target=drain, daemon=True).start()
		start = time.monotonic()
		console.write((b'x' * 200 + b'\n') * 2000)
		self.assertLess(time.monotonic() - start, 1)
		deadline = time.monotonic() + 5
		while sum(received) < 10000 and time.monotonic() < deadline:
			time.sleep(0.05)
		self.assertGreater(sum(received), 10000)

	def test_large_write_reaches_a_reading_program(self):
		console = self._start('wc -c')
		data = (b'y' * 199 + b'\n') * 500
		console.write(data)
		console.write(b'\x04')
		self.assertIn(b'100000', _read_until(console, b'100000', timeout=10))

	def test_write_after_close_raises(self):
		console = self._start('sleep 10')
		console.close()
		with self.assertRaises(OSError):
			console.write(b'x')

	def test_master_is_not_inherited_by_later_programs(self):
		console = self._start('sleep 10')
		self.assertFalse(os.get_inheritable(console._fd))

	def test_frozen_app_environment_does_not_reach_the_shell(self):
		os.environ['_PYI_ARCHIVE_FILE'] = '/Applications/fman.app'
		self.addCleanup(os.environ.pop, '_PYI_ARCHIVE_FILE', None)
		console = self._start('echo "pyi:${_PYI_ARCHIVE_FILE}:end"')
		self.assertIn(b'pyi::end', _read_until(console, b':end'))

	def test_missing_folder_is_named_in_the_error(self):
		missing = os.path.join(self.cwd, 'gone')
		with self.assertRaises(FileNotFoundError) as context:
			PseudoConsole(['/bin/sh'], missing, 80, 24)
		self.assertEqual(missing, context.exception.filename)

	def test_missing_program_raises(self):
		with self.assertRaises(OSError):
			PseudoConsole(['/no/such/shell'], self.cwd, 80, 24)

	def test_ctrl_c_interrupts_a_program_that_stopped_reading_a_paste(self):
		# A busy program in non-canonical mode leaves a large paste unsent;
		# Ctrl+C queued behind it would never reach the terminal.
		import threading
		console = self._start('stty -icanon; echo ready; sleep 15; echo late')
		_read_until(console, b'ready')
		threading.Thread(
			target=lambda: [None for _ in iter(lambda: console.read(4096), b'')],
			daemon=True,
		).start()
		console.write(b'x' * 5000)
		time.sleep(0.3)
		console.write(b'\x03')
		self.assertTrue(console.wait(3000))

	def test_ctrl_c_after_a_finished_write_is_typed_normally(self):
		console = self._start('stty raw -echo; head -c 2 | od -c')
		time.sleep(0.3)
		console.write(b'a')
		time.sleep(0.2)
		console.write(b'\x03')
		self.assertIn(b'003', _read_until(console, b'003'))

	def test_discard_invalidates_a_write_dequeued_before_interrupt(self):
		from queue import Queue
		from threading import Event
		from unittest.mock import patch
		dequeued, resume = Event(), Event()
		class PausedQueue(Queue):
			def get(self, *args, **kwargs):
				item = super().get(*args, **kwargs)
				dequeued.set()
				resume.wait(5)
				return item
		with patch('core.pane_terminal.posix_pty.queue.Queue', PausedQueue):
			console = self._start('cat')
		self.addCleanup(resume.set)
		console.write(b'abandoned\n')
		self.assertTrue(dequeued.wait(2))
		console._discard_unsent()
		resume.set()
		console.write(b'kept\n')
		output = _read_until(console, b'kept')
		self.assertNotIn(b'abandoned', output)

	def test_a_failing_size_step_blames_neither_folder_nor_shell(self):
		from unittest.mock import patch
		with patch('core.pane_terminal.posix_pty._set_size',
				side_effect=OSError(25, 'Inappropriate ioctl for device')):
			with self.assertRaises(OSError) as context:
				PseudoConsole(['/bin/sh'], self.cwd, 80, 24)
		self.assertIsNone(context.exception.filename)
