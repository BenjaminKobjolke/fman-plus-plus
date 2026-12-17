"""HTTP server whose error replies survive an unread request body."""

from http.server import ThreadingHTTPServer
from socket import SHUT_WR
from time import monotonic

_DRAIN_SECONDS = 1


class DrainingHTTPServer(ThreadingHTTPServer):
	def shutdown_request(self, request):
		# Closing with unread input makes Windows reset the connection, which
		# can discard the reply before the client reads it.
		try:
			request.shutdown(SHUT_WR)
			request.settimeout(_DRAIN_SECONDS)
			deadline = monotonic() + _DRAIN_SECONDS
			while monotonic() < deadline and request.recv(65536):
				pass
		except OSError:
			pass
		self.close_request(request)
