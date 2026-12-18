"""A shell on a POSIX pseudo-terminal: the macOS twin of conpty.py.

It offers the same methods as conpty.PseudoConsole, so TerminalSession does
not need to know which one it drives.
"""
from typing import Optional

import errno
import fcntl
import os
import queue
import select
import signal
import struct
import termios
import threading
import time

# Long enough for a GUI-thread close to be noticed quickly by the reader.
_POLL_SECONDS = 0.1
# Keys the terminal turns into signals: termios c_cc index and signal.
_SIGNAL_KEYS = {
	b'\x03': (termios.VINTR, signal.SIGINT),
	b'\x1c': (termios.VQUIT, signal.SIGQUIT),
	b'\x1a': (termios.VSUSP, signal.SIGTSTP),
}


class PseudoConsole:
	"""A child process whose controlling terminal is a new pseudo-terminal."""

	def __init__(
		self, argv: list[str], cwd: Optional[str], cols: int, rows: int,
	) -> None:
		import pty  # Not available on Windows.
		self._closed = False
		self._lock = threading.Lock()
		self._exit_status = None
		self._pending = queue.Queue()
		# Writes queued but not yet fully sent; a discard bumps generation.
		self._unsent = 0
		self._generation = 0
		error_read, error_write = os.pipe()
		os.set_inheritable(error_write, False)
		env = _shell_environment()
		pid, self._fd = pty.fork()
		if pid == pty.CHILD:
			# Only the exec below may run here: this is a copy of fman, and
			# returning would run its other threads' code in the child.
			step = b'chdir'
			try:
				os.close(error_read)
				if cwd is not None:
					os.chdir(cwd)
				step = b'size'
				_set_size(0, cols, rows)
				step = b'exec'
				os.execvpe(argv[0], argv, env)
			except OSError as e:
				code = str(e.errno or errno.ENOEXEC).encode()
				os.write(error_write, step + b':' + code)
			finally:
				os._exit(127)
		self._pid = pid
		os.close(error_write)
		# Empty means exec succeeded and closed the pipe; else step:errno.
		with os.fdopen(error_read, 'rb') as reader:
			failure = reader.read()
		if failure:
			self.wait(1000)
			os.close(self._fd)
			self._closed = True
			step, code = failure.split(b':')
			code = int(code)
			filename = {b'chdir': cwd, b'exec': argv[0]}.get(step)
			raise OSError(code, os.strerror(code), filename)
		# Not inherited, or every later shell (and 7-Zip) holds this one's
		# terminal open and can type into it.
		os.set_inheritable(self._fd, False)
		# Writes must never wait for the shell: they come from the GUI thread.
		os.set_blocking(self._fd, False)
		_set_size(self._fd, cols, rows)
		threading.Thread(target=self._write_pending, daemon=True).start()

	@property
	def pid(self) -> int:
		return self._pid

	def read(self, n: int) -> bytes:
		"""Block until output arrives; b'' once the shell is gone or closed."""
		while True:
			try:
				ready = select.select([self._fd], [], [], _POLL_SECONDS)[0]
			except (OSError, ValueError):
				return b''
			with self._lock:
				if self._closed:
					return b''
				if not ready:
					continue
				try:
					return os.read(self._fd, n)
				except BlockingIOError:
					continue
				except OSError as e:
					# macOS and Linux report a hung-up terminal as EIO.
					if e.errno in (errno.EIO, errno.EBADF):
						return b''
					raise

	def write(self, data: bytes) -> None:
		"""
		Queue data for the shell and return at once. A large paste fills the
		terminal's input queue and the echo its output; waiting for that in
		the GUI thread, which also holds up the reader, froze fman.
		"""
		if self._closed:
			raise OSError(errno.EBADF, 'The terminal is closed')
		data = bytes(data)
		if data in _SIGNAL_KEYS and self._unsent:
			# A program that stopped reading leaves a paste unsent, and the
			# key would wait behind it. Drop the paste, as a terminal's own
			# Ctrl+C discards typed-ahead input, and signal like the terminal.
			self._discard_unsent()
			if self._signal(data):
				return
		with self._lock:
			self._unsent += 1
			self._pending.put((self._generation, data))

	def _discard_unsent(self) -> None:
		with self._lock:
			self._generation += 1
			while True:
				try:
					data = self._pending.get_nowait()
				except queue.Empty:
					break
				if data is None:
					# close() is waiting for the writer to stop.
					self._pending.put(None)
					break
			# The write in progress is abandoned too (generation changed).
			self._unsent = 0

	def _signal(self, key: bytes) -> bool:
		index, signal_number = _SIGNAL_KEYS[key]
		with self._lock:
			if self._closed:
				return False
			try:
				attributes = termios.tcgetattr(self._fd)
				if not attributes[3] & termios.ISIG or \
						attributes[6][index] != key:
					return False
				os.killpg(os.tcgetpgrp(self._fd), signal_number)
			except OSError:
				return False
		return True

	def _write_pending(self) -> None:
		while True:
			pending = self._pending.get()
			if pending is None:
				return
			generation, data = pending
			view = memoryview(data)
			while view:
				try:
					ready = select.select([], [self._fd], [], _POLL_SECONDS)[1]
				except (OSError, ValueError):
					return
				with self._lock:
					if self._closed:
						return
					if self._generation != generation:
						break
					if not ready:
						continue
					try:
						view = view[os.write(self._fd, view):]
					except BlockingIOError:
						continue
					except OSError:
						return
			with self._lock:
				if self._generation == generation:
					self._unsent -= 1

	def resize(self, cols: int, rows: int) -> None:
		with self._lock:
			if not self._closed:
				# The kernel sends SIGWINCH to the terminal's foreground job.
				_set_size(self._fd, cols, rows)

	def wait(self, timeout_ms: int) -> bool:
		deadline = time.monotonic() + timeout_ms / 1000
		while True:
			if self._poll():
				return True
			if time.monotonic() >= deadline:
				return False
			time.sleep(min(0.02, max(0, deadline - time.monotonic())))

	def terminate_process(self) -> None:
		if not self._poll():
			try:
				os.kill(self._pid, signal.SIGKILL)
			except ProcessLookupError:
				pass

	def close(self) -> None:
		with self._lock:
			if self._closed:
				return
			self._closed = True
			os.close(self._fd)
		self._pending.put(None)
		# Closing hangs up the terminal, which ends the shell (SIGHUP). Reap
		# it then, or every closed terminal leaves a zombie behind.
		if not self._poll():
			threading.Thread(target=self._reap, daemon=True).start()

	def _reap(self) -> None:
		try:
			os.waitpid(self._pid, 0)
		except ChildProcessError:
			pass

	def _poll(self) -> bool:
		if self._exit_status is None:
			try:
				pid, status = os.waitpid(self._pid, os.WNOHANG)
			except ChildProcessError:
				pid, status = self._pid, 0
			if pid == 0:
				return False
			self._exit_status = status
		return True


def _shell_environment() -> dict:
	# A frozen fman runs with PyInstaller's _PYI_* variables set; another
	# PyInstaller app started from the shell would read them as its own.
	env = {
		key: value for key, value in os.environ.items()
		if not key.startswith('_PYI_')
	}
	env['TERM'] = 'xterm-256color'
	env.pop('TERM_PROGRAM', None)
	return env


def _set_size(fd: int, cols: int, rows: int) -> None:
	fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
