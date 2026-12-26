"""Start the context menu helper and talk to it, from fman's side."""

from dataclasses import dataclass
from fbs_runtime.application_context import is_frozen
from fman.impl.context_menu_entries import Submenu, walk_menu_entries
from fman.impl.system_context_menu import HELPER_ARG
from fman.impl.system_context_menu.helper import TOKEN_VARIABLE
from fman.impl.system_context_menu.models import Activity, \
	FailureStage, MenuCancelled, MenuFailed, MenuRequest, MenuResult, \
	ShellInvoked
from fman.impl.system_context_menu.protocol import FrameReader, \
	MAX_REPLY_BYTES, ProtocolError, decode_reply, \
	encode_action_accepted, encode_request, is_valid_hello
from functools import partial
from pathlib import Path
from PyQt5.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, \
	pyqtSignal
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from secrets import token_hex
from typing import Callable, Optional, Tuple, Union

import ctypes
import fman
import sys

# How long the helper may take to start, for one native call and to clean up.
_DEADLINE_TICKS = 10
_TICK_MS = 500
# How long a helper that dropped the connection or was killed may still run.
_EXIT_GRACE_MS = 1000

@dataclass(frozen=True)
class HelperCommand:
	program: str
	arguments: Tuple[str, ...]

def get_helper_command(channel: str) -> HelperCommand:
	arguments = HELPER_ARG, channel
	if not is_frozen():
		arguments = str(Path(fman.__file__).with_name('main.py')), *arguments
	return HelperCommand(sys.executable, arguments)

def _allow_foreground(socket: QLocalSocket) -> None:
	"""Only the foreground process, fman, can pass the keyboard on."""
	process_id = ctypes.c_ulong()
	# Not QProcess.processId(), which is only a launcher during development.
	if ctypes.windll.kernel32.GetNamedPipeClientProcessId(
		ctypes.c_void_p(int(socket.socketDescriptor())),
		ctypes.byref(process_id)
	):
		ctypes.windll.user32.AllowSetForegroundWindow(process_id)

class Deadline(QTimer):
	"""Counts ticks, so that time in which fman itself was stuck is no delay."""
	expired = pyqtSignal()
	def __init__(self, parent: Optional[QObject] = None) -> None:
		super().__init__(parent)
		self.setInterval(_TICK_MS)
		self.timeout.connect(self._on_tick)
	def arm(self) -> None:
		self._ticks_left = _DEADLINE_TICKS
		self.start()
	def _on_tick(self) -> None:
		self._ticks_left -= 1
		if not self._ticks_left:
			self.stop()
			self.expired.emit()

class HelperSession(QObject):
	"""One helper process that serves one menu.

	Keep a reference until the process has ended: deleting this object kills it.
	"""

	# Emits one MenuResult, possibly before start() returns.
	finished = pyqtSignal(object)
	# Emits once after that, when the process is gone: a MenuFailed when it
	# crashed after its result or did not finish its action, otherwise None.
	ended = pyqtSignal(object)

	def __init__(
		self, request: MenuRequest,
		get_command: Callable[[str], HelperCommand] = get_helper_command,
		parent: Optional[QObject] = None
	) -> None:
		super().__init__(parent)
		self._request = request
		self._get_command = get_command
		self._channel = 'fman-context-menu-' + token_hex(16)
		self._token = token_hex(32)
		self._is_finished = False
		self._has_ended = False
		self._is_killed = False
		self._is_stopped = False
		self._runs_action = False
		self._timeout: Optional[MenuFailed] = None
		# The connection that authenticated itself:
		self._socket: Optional[QLocalSocket] = None
		self._server = QLocalServer(self)
		self._server.setSocketOptions(QLocalServer.UserAccessOption)
		self._server.newConnection.connect(self._on_new_connection)
		self._process = QProcess(self)
		self._process.errorOccurred.connect(self._on_process_error)
		self._process.finished.connect(self._on_process_finished)
		self._exit_grace = QTimer(self)
		self._exit_grace.setSingleShot(True)
		self._exit_grace.timeout.connect(self._on_exit_grace_over)
		self._deadline = Deadline(self)
		self._deadline.expired.connect(self._on_deadline)
	def start(self) -> None:
		try:
			self._request_data = encode_request(self._request)
		except ProtocolError:
			self._fail_to_start()
			return
		if not self._server.listen(self._channel):
			self._fail_to_start()
			return
		environment = QProcessEnvironment.systemEnvironment()
		environment.insert(TOKEN_VARIABLE, self._token)
		self._process.setProcessEnvironment(environment)
		# Shell extensions may print file names, and nobody reads the output.
		self._process.setStandardInputFile(QProcess.nullDevice())
		self._process.setStandardOutputFile(QProcess.nullDevice())
		self._process.setStandardErrorFile(QProcess.nullDevice())
		command = self._get_command(self._channel)
		self._deadline.arm()
		self._process.start(command.program, command.arguments)
	@property
	def has_active_action(self) -> bool:
		return self._runs_action and not self._has_ended
	def stop(self) -> None:
		"""Ask the helper to exit, and soon kill it if it does not."""
		if self._has_ended:
			return
		self._is_stopped = True
		self._finish(MenuCancelled())
		self._process.terminate()
		self._exit_grace.start(_EXIT_GRACE_MS)
	def wait_for_exit(self, milliseconds: int) -> None:
		"""Without handling events."""
		if not self._has_ended:
			self._process.waitForFinished(milliseconds)
	def kill(self) -> None:
		if not self._has_ended:
			self._kill()
	@property
	def _stage(self) -> FailureStage:
		return FailureStage.STARTUP if self._socket is None \
			else FailureStage.MENU
	def _on_new_connection(self) -> None:
		while self._server.hasPendingConnections():
			socket = self._server.nextPendingConnection()
			read = partial(self._read, socket, FrameReader(MAX_REPLY_BYTES))
			socket.readyRead.connect(read)
			# Qt may report the end of the connection before its last data.
			socket.disconnected.connect(read)
			read()
	def _read(self, socket: QLocalSocket, reader: FrameReader) -> None:
		try:
			for frame in reader.frames(bytes(socket.readAll())):
				if self._is_finished:
					return
				if socket is self._socket:
					self._on_reply(decode_reply(frame, self._action_ids))
				else:
					self._authenticate(socket, frame)
		except ProtocolError:
			if socket is self._socket:
				if not self._is_finished:
					self._process.kill()
					self._finish(MenuFailed(FailureStage.MENU))
			else:
				# A stranger must not be able to end the real helper's session.
				socket.abort()
	def _on_reply(self, reply: Union[Activity, MenuResult]) -> None:
		match reply:
			case Activity.BUSY:
				self._deadline.arm()
			case Activity.IDLE:
				self._deadline.stop()
			case _:
				self._finish(reply)
	@property
	def _action_ids(self) -> frozenset[int]:
		return frozenset(
			entry.action_id for _, entry in walk_menu_entries(self._request.entries)
			if not isinstance(entry, Submenu) and entry.action_id is not None
		)
	def _authenticate(self, socket: QLocalSocket, frame: bytes) -> None:
		if self._socket is not None or not is_valid_hello(frame, self._token):
			raise ProtocolError('Not authenticated')
		self._socket = socket
		self._server.close()
		_allow_foreground(socket)
		socket.disconnected.connect(self._on_disconnected)
		socket.write(self._request_data)
	def _on_disconnected(self) -> None:
		# Everything the helper sent has been read: see _on_new_connection().
		if self._is_finished:
			return
		if self._process.state() == QProcess.NotRunning:
			self._on_helper_lost()
		else:
			# Killing at once would replace the exit code of a crash.
			self._exit_grace.start(_EXIT_GRACE_MS)
	def _on_deadline(self) -> None:
		self._timeout = MenuFailed(self._stage, timed_out=True)
		self._kill()
	def _kill(self) -> None:
		self._is_killed = True
		self._process.kill()
		self._exit_grace.start(_EXIT_GRACE_MS)
	def _on_exit_grace_over(self) -> None:
		if self._is_killed:
			# Windows cannot end a process while a driver blocks it.
			self._on_helper_lost()
		else:
			self._kill()
	def _on_process_finished(self) -> None:
		if self._is_finished:
			self._end()
		elif self._socket is None or \
			self._socket.state() == QLocalSocket.UnconnectedState:
			self._on_helper_lost()
	def _on_helper_lost(self) -> None:
		self._finish(
			self._timeout or MenuFailed(self._stage, self._process.exitCode())
		)
	def _on_process_error(self, error: QProcess.ProcessError) -> None:
		if error == QProcess.FailedToStart:
			self._fail_to_start()
	def _fail_to_start(self) -> None:
		self._finish(MenuFailed(FailureStage.STARTUP))
		self._end()
	def _finish(self, result: MenuResult) -> None:
		if self._is_finished:
			return
		self._is_finished = True
		self._has_reported_crash = isinstance(result, MenuFailed) \
			and result.is_crash
		self._runs_action = isinstance(result, ShellInvoked)
		self._server.close()
		if self._socket is not None:
			if self._runs_action:
				self._socket.write(encode_action_accepted())
			# Lets the helper exit.
			self._socket.disconnectFromServer()
		if self._runs_action:
			# What the user started may take as long as it needs.
			self._deadline.stop()
		else:
			self._deadline.arm()
		self.finished.emit(result)
		if self._process.state() == QProcess.NotRunning:
			self._end()
	def _end(self) -> None:
		if self._has_ended:
			return
		self._has_ended = True
		self._deadline.stop()
		self._exit_grace.stop()
		self.ended.emit(self._get_late_failure())
	def _get_late_failure(self) -> Optional[MenuFailed]:
		if self._is_stopped or self._has_reported_crash:
			return None
		exit_code = self._process.exitCode()
		if self._runs_action:
			return MenuFailed(FailureStage.INVOCATION, exit_code) \
				if exit_code else None
		failure = MenuFailed(FailureStage.CLEANUP, exit_code)
		return failure if failure.is_crash else None
