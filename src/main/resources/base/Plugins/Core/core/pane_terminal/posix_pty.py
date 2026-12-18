"""A shell on a POSIX pseudo-terminal: the macOS twin of conpty.py.

It offers the same methods as conpty.PseudoConsole, so TerminalSession does
not need to know which one it drives.
"""
from typing import Optional

import errno
import fcntl
import os
import select
import signal
import struct
import termios
import threading
import time

# Long enough for a GUI-thread close to be noticed quickly by the reader.
_POLL_SECONDS = 0.1


class PseudoConsole:
	"""A child process whose controlling terminal is a new pseudo-terminal."""

	def __init__(
		self, argv: list[str], cwd: Optional[str], cols: int, rows: int,
	) -> None:
		import pty  # Not available on Windows.
		self._closed = False
		self._lock = threading.Lock()
		self._exit_status = None
		error_read, error_write = os.pipe()
		os.set_inheritable(error_write, False)
		env = dict(os.environ, TERM='xterm-256color')
		env.pop('TERM_PROGRAM', None)
		pid, self._fd = pty.fork()
		if pid == pty.CHILD:
			# Only the exec below may run here: this is a copy of fman, and
			# returning would run its other threads' code in the child.
			try:
				os.close(error_read)
				if cwd is not None:
					os.chdir(cwd)
				_set_size(0, cols, rows)
				os.execvpe(argv[0], argv, env)
			except OSError as e:
				os.write(error_write, str(e.errno or errno.ENOEXEC).encode())
			finally:
				os._exit(127)
		self._pid = pid
		os.close(error_write)
		# Empty means exec succeeded and closed the pipe; else the errno.
		with os.fdopen(error_read, 'rb') as reader:
			failure = reader.read()
		if failure:
			self.wait(1000)
			os.close(self._fd)
			self._closed = True
			code = int(failure)
			raise OSError(code, os.strerror(code), argv[0])
		_set_size(self._fd, cols, rows)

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
				except OSError as e:
					# macOS and Linux report a hung-up terminal as EIO.
					if e.errno in (errno.EIO, errno.EBADF):
						return b''
					raise

	def write(self, data: bytes) -> None:
		with self._lock:
			if self._closed:
				raise OSError(errno.EBADF, 'The terminal is closed')
			view = memoryview(data)
			while view:
				view = view[os.write(self._fd, view):]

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


def _set_size(fd: int, cols: int, rows: int) -> None:
	fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
