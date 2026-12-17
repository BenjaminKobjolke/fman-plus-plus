"""Current-window targets for native demo still captures."""

import json
import socket
from unittest import TestCase
from unittest.mock import MagicMock, patch

from PyQt5.QtWidgets import QApplication, QWidget
from automated_screenshot_connector import DemoClient
from automated_screenshot_connector.steps import CustomStep, DemoScript

from fman.impl.demo import DemoPlayer, ScreenStill


class DemoCurrentWindowTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self):
		self.window = QWidget()
		self.window.show()
		self.addCleanup(self.window.close)

	def _player(self, client, startup_hwnd):
		return DemoPlayer(
			self.window, client,
			DemoScript(id=99, name='test', steps=()), startup_hwnd,
			MagicMock(), plugin_support=MagicMock(),
		)

	def test_plain_still_uses_current_handle_after_stale_startup_handle(self):
		client = MagicMock()
		player = self._player(client, 123)
		current_hwnd = int(self.window.winId())

		with patch('fman.impl.demo.QTimer'):
			player._execute(CustomStep(ScreenStill('still')))

		client.send_screenshot.assert_called_once_with('still', hwnd=current_hwnd)

	def test_plain_still_reads_handle_again_for_each_request(self):
		client = MagicMock()
		player = self._player(client, 123)

		with patch.object(self.window, 'winId', side_effect=(456, 789)):
			with patch('fman.impl.demo.QTimer'):
				player._execute(CustomStep(ScreenStill('first')))
				player._execute(CustomStep(ScreenStill('second')))

		self.assertEqual([
			(('first',), {'hwnd': 456}),
			(('second',), {'hwnd': 789}),
		], [call for call in client.send_screenshot.call_args_list])

	def test_real_client_sends_current_handle_without_png(self):
		with socket.socket() as server:
			server.bind(('127.0.0.1', 0))
			server.listen(1)
			server.settimeout(2)
			client = DemoClient(server.getsockname()[1])
			self.addCleanup(client.close)
			connection, _ = server.accept()
			with connection:
				connection.settimeout(2)
				player = self._player(client, 123)
				with patch('fman.impl.demo.QTimer'):
					player._execute(CustomStep(ScreenStill('still')))
				payload = json.loads(connection.makefile('rb').readline())

		self.assertEqual('screenshot', payload['event'])
		self.assertEqual('still', payload['name'])
		self.assertEqual(int(self.window.winId()), payload['hwnd'])
		self.assertNotIn('png', payload)
