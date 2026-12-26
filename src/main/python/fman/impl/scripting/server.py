"""Serve the authenticated local HTTP interface for scripting fman."""

from functools import partial
from threading import Thread

from fman.impl.scripting.request_handler import (
	RequestContext, ScriptingRequestHandler,
)
from fman.impl.util.draining_http_server import DrainingHTTPServer


class ScriptingServer:
	def __init__(
		self, config, token, actions, automation_actions=None, link_capture=None,
	):
		self._config = config
		self._link_capture = link_capture
		context = RequestContext(
			config, token, actions, automation_actions, link_capture)
		self._server = _ThreadingHTTPServer(
			(config.bind_address, config.port),
			partial(ScriptingRequestHandler, context),
		)
		self._server.daemon_threads = True
		self._thread = None
		self._link_capture_installed = False

	@property
	def port(self):
		return self._server.server_address[1]

	def start(self):
		if self._thread is not None:
			return
		if self._link_capture is not None and self._config.automation:
			self._link_capture.install()
			self._link_capture_installed = True
		self._thread = Thread(target=self._server.serve_forever, daemon=True)
		self._thread.start()

	def stop(self):
		if self._thread is not None:
			self._server.shutdown()
		self._server.server_close()
		self._thread = None
		if self._link_capture_installed:
			self._link_capture.uninstall()
			self._link_capture_installed = False


class _ThreadingHTTPServer(DrainingHTTPServer):
	allow_reuse_address = True
