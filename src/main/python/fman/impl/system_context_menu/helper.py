"""The helper process, which hosts the native menu so that fman cannot crash."""

from fman.impl.system_context_menu.models import Activity, MenuRequest, \
	MenuResult, ShellInvoked
from fman.impl.system_context_menu.protocol import FrameReader, \
	MAX_REPLY_BYTES, MAX_REQUEST_BYTES, ProtocolError, decode_request, \
	encode_activity, encode_hello, encode_result
from PyQt5.QtCore import QCoreApplication
from PyQt5.QtNetwork import QLocalSocket
from typing import Callable, Optional, Sequence

import os

TOKEN_VARIABLE = 'FMAN_CONTEXT_MENU_TOKEN'

_EXIT_OK = 0
_EXIT_NO_SESSION = 1
_CONNECT_TIMEOUT_MS = 5000
_NO_TIMEOUT = -1

class FmanConnection:
	"""What the helper tells fman after it received the request."""
	def __init__(self, socket: QLocalSocket) -> None:
		self._socket = socket
	def send_activity(self, activity: Activity) -> None:
		"""fman ends this process when it stays busy for too long."""
		_send(self._socket, encode_activity(activity))
	def send_result(self, result: MenuResult) -> None:
		_send(self._socket, encode_result(result))
	def start_action(self) -> bool:
		"""False when fman gave up on this process, which it may then kill."""
		self.send_result(ShellInvoked())
		return _receive(self._socket, MAX_REPLY_BYTES) is not None

def _show_native_menu(
	request: MenuRequest, connection: FmanConnection
) -> None:
	# Not at the top, because fman's own process imports this module too.
	from fman.impl.system_context_menu.shell_lifetime import show_native_menu
	show_native_menu(request, connection)

def run_helper(
	args: Sequence[str],
	show_menu: Callable[
		[MenuRequest, FmanConnection], None
	] = _show_native_menu
) -> int:
	"""Serve one menu for the fman process that started this one."""
	# Removed, because programs started from the menu inherit the environment.
	token = os.environ.pop(TOKEN_VARIABLE, None)
	if token is None or len(args) != 1:
		return _EXIT_NO_SESSION
	# Referenced, because Qt needs it for as long as the socket lives.
	app = QCoreApplication([]) # noqa: F841
	socket = QLocalSocket()
	socket.connectToServer(args[0])
	if not socket.waitForConnected(_CONNECT_TIMEOUT_MS):
		return _EXIT_NO_SESSION
	_send(socket, encode_hello(token))
	try:
		data = _receive(socket, MAX_REQUEST_BYTES)
		if data is None:
			return _EXIT_NO_SESSION
		request = decode_request(data)
	except ProtocolError:
		return _EXIT_NO_SESSION
	show_menu(request, FmanConnection(socket))
	# fman hangs up once it has the result. Exiting earlier could lose it.
	if socket.state() == QLocalSocket.ConnectedState:
		socket.waitForDisconnected(_NO_TIMEOUT)
	return _EXIT_OK

def _receive(socket: QLocalSocket, max_bytes: int) -> Optional[bytes]:
	"""None means that fman hung up, for instance because it was closed."""
	reader = FrameReader(max_bytes)
	# Data can arrive together with the end of the connection.
	while socket.waitForReadyRead(_NO_TIMEOUT) or socket.bytesAvailable():
		for frame in reader.frames(bytes(socket.readAll())):
			return frame
	return None

def _send(socket: QLocalSocket, data: bytes) -> None:
	socket.write(data)
	while socket.bytesToWrite() and socket.waitForBytesWritten(_NO_TIMEOUT):
		pass
