import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PyQt5.QtCore import QPoint

from fman.impl.scripting.actions import InvalidPane, ScriptingActions, UnknownCommand
from fman.impl.scripting.automation import (
	AutomationActions, FileListHidden, UnknownFile, UnknownScreen, UnsafeDrag,
	WindowSize,
)
from fman.impl.scripting.listing_readout import ListingReadout
from fman.impl.scripting.clipboard_check import ClipboardCheck
from fman.impl.scripting.config import ScriptingApiConfig
from fman.impl.scripting.external_drop import DropRequest, DropResult
from fman.impl.scripting.pane_drag import PaneDragRequest
from fman.impl.scripting.link_capture import LinkCapture
from fman.impl.scripting.server import ScriptingServer
from fman.impl.status_message_state import StatusMessageSnapshot


class ScriptingServerTest(TestCase):
	TOKEN = 'secret-token'

	def setUp(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})),
			port=0,
		)
		self.actions = MagicMock(spec=ScriptingActions)
		self.actions.get_state.return_value = {'active_pane': 0, 'panes': []}
		self.actions.get_commands.return_value = {
			'pane': ['open_directory'],
			'application': [],
			'allowed': ['open_directory'],
		}
		self.server = ScriptingServer(config, self.TOKEN, self.actions)
		self.server.start()
		self.base_url = 'http://127.0.0.1:%s' % self.server.port

	def tearDown(self):
		self.server.stop()

	def test_state_and_commands_routes_return_action_data(self):
		self.assertEqual(
			{'active_pane': 0, 'panes': []},
			self._request('GET', '/v1/state'),
		)
		self.assertEqual(
			self.actions.get_commands.return_value,
			self._request('GET', '/v1/commands'),
		)

	def test_command_route_dispatches_allowed_command(self):
		self.actions.run_command.return_value = None

		response = self._request('POST', '/v1/command', {
			'name': 'open_directory', 'args': {'url': 'file:///tmp'}, 'pane': 1,
		})

		self.assertEqual({'ok': True}, response)
		self.actions.run_command.assert_called_once_with(
			'open_directory', {'url': 'file:///tmp'}, 1,
		)

	def test_missing_and_wrong_tokens_are_rejected(self):
		for token in (None, 'wrong-token'):
			with self.subTest(token=token):
				self.assertEqual(401, self._request_error(
					'GET', '/v1/state', token=token,
				))

	def test_origin_header_is_rejected(self):
		self.assertEqual(403, self._request_error(
			'GET', '/v1/state', headers={'Origin': 'https://example.test'},
		))

	def test_disallowed_command_is_rejected_without_dispatch(self):
		self.assertEqual(403, self._request_error('POST', '/v1/command', {
			'name': 'delete_permanently',
		}))
		self.actions.run_command.assert_not_called()

	def test_unknown_command_and_path_are_not_found(self):
		self.actions.run_command.side_effect = UnknownCommand('missing')
		self.assertEqual(404, self._request_error('POST', '/v1/command', {
			'name': 'open_directory',
		}))
		self.assertEqual(404, self._request_error('GET', '/v1/missing'))

	def test_invalid_json_shape_and_pane_are_bad_requests(self):
		self.assertEqual(400, self._raw_error('POST', '/v1/command', b'{'))
		self.assertEqual(400, self._request_error('POST', '/v1/command', {
			'name': 'open_directory', 'args': [],
		}))
		self.actions.run_command.side_effect = InvalidPane('out of range')
		self.assertEqual(400, self._request_error('POST', '/v1/command', {
			'name': 'open_directory',
		}))

	def test_oversized_content_length_is_rejected(self):
		request = Request(
			self.base_url + '/v1/command',
			data=b'{}',
			headers=self._headers(),
			method='POST',
		)
		request.add_header('Content-Length', str(1024 * 1024 + 1))
		with self.assertRaises(HTTPError) as caught:
			urlopen(request, timeout=3)
		self.assertEqual(413, caught.exception.code)

	def test_request_from_disallowed_client_is_rejected_by_config(self):
		config = ScriptingApiConfig.from_settings(_Settings({
			'scripting_api': {'allowed_hosts': ['192.168.1.5']},
		}))
		self.assertFalse(config.is_client_allowed('192.168.1.6'))

	def test_automation_routes_are_disabled_by_default(self):
		for method, path, payload in (
			('GET', '/v1/clipboard-check?pane=0&forward_slashes=0', None),
			('GET', '/v1/files', None), ('GET', '/v1/screenshot', None),
			('GET', '/v1/dialog', None), ('GET', '/v1/viewer', None),
			('GET', '/v1/links', None), ('GET', '/v1/native-windows', None),
			('POST', '/v1/window', {'width': 1280, 'height': 768}),
			('POST', '/v1/native-windows/close', {}),
			('POST', '/v1/hover', {'x': 1, 'y': 2}),
			('POST', '/v1/keys', {'keys': ['A']}),
			('POST', '/v1/click', {'x': 1, 'y': 2}),
			('POST', '/v1/drag', {
				'x': 1, 'y': 2, 'to_x': 3, 'to_y': 4,
			}),
			('POST', '/v1/drop', {
				'pane': 0, 'files': ['C:/temp/drop.txt'],
			}),
			('POST', '/v1/drag-files', {
				'source_pane': 0, 'files': ['file:///source.txt'], 'pane': 1,
			}),
		):
			with self.subTest(path=path):
				self.assertEqual(403, self._request_error(method, path, payload))

	def test_clipboard_check_route_serializes_result_and_validates_query(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		def clipboard_result(pane, forward_slashes):
			if pane < 0 or pane > 1:
				raise InvalidPane('Pane index is out of range.')
			return ClipboardCheck(
				pane, 'file:///fixture', '/fixture', False, True, False)
		actions.check_clipboard.side_effect = clipboard_result
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual({
				'pane': 1, 'path': 'file:///fixture', 'expected_text': '/fixture',
				'matches': False, 'no_chosen_files': True, 'ok': False,
			}, self._request_at(base_url, 'GET',
				'/v1/clipboard-check?pane=1&forward_slashes=0'))
			self.assertEqual({'pane': 0, 'path': 'file:///fixture',
				'expected_text': '/fixture', 'matches': False,
				'no_chosen_files': True, 'ok': False},
				self._request_at(base_url, 'GET', '/v1/clipboard-check'))
			self._request_at(base_url, 'GET',
				'/v1/clipboard-check?pane=1&forward_slashes=1')
			self.assertEqual([
				((1, False), {}), ((0, False), {}), ((1, True), {}),
			], [(call.args, call.kwargs)
				for call in actions.check_clipboard.call_args_list])
			for query in (
				'pane=nope', 'pane=1&pane=0', 'pane=-1', 'pane=9',
				'forward_slashes=2',
				'forward_slashes=0&forward_slashes=1',
			):
				with self.subTest(query=query):
					self.assertEqual(400, self._request_error_at(
						base_url, 'GET', '/v1/clipboard-check?' + query))
			self.assertEqual(401, self._request_error_at(
				base_url, 'GET', '/v1/clipboard-check', token=None))
			self.assertEqual(403, self._request_error_at(
				base_url, 'GET', '/v1/clipboard-check',
				headers={'Origin': 'https://example.test'}))
			self.assertEqual(4, actions.check_clipboard.call_count)
		finally:
			server.stop()

	def test_disabled_clipboard_check_never_reads_the_clipboard(self):
		actions = MagicMock(spec=AutomationActions)
		server = ScriptingServer(self.server._config, self.TOKEN,
			self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual(403, self._request_error_at(
				base_url, 'GET', '/v1/clipboard-check'))
			actions.check_clipboard.assert_not_called()
		finally:
			server.stop()

	def test_links_route_is_unavailable_without_link_capture(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual(503, self._request_error_at(
				base_url, 'GET', '/v1/links'))
		finally:
			server.stop()

	def test_status_route_serializes_snapshot_and_preserves_links_history(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		snapshot = StatusMessageSnapshot(
			42, 'Copied 2 files', 1000, 1750, 'Copied 2 files', True, True)
		actions.get_status_snapshot.return_value = snapshot
		link_capture = MagicMock(spec=LinkCapture)
		link_capture.snapshot.return_value = {
			'opened_urls': ['https://example.test/help'],
			'status_messages': ['Copied 2 files'],
		}
		server = ScriptingServer(
			config, self.TOKEN, self.actions, actions, link_capture)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual({
				'message_id': 42,
				'message_text': 'Copied 2 files',
				'shown_at_ms': 1000,
				'sampled_at_ms': 1750,
				'current_text': 'Copied 2 files',
				'active': True,
				'visible': True,
			}, self._request_at(base_url, 'GET', '/v1/status'))
			self.assertEqual({
				'opened_urls': ['https://example.test/help'],
				'status_messages': ['Copied 2 files'],
			}, self._request_at(base_url, 'GET', '/v1/links'))
			actions.get_status_snapshot.assert_called_once_with()
			link_capture.snapshot.assert_called_once_with()
		finally:
			server.stop()

	def test_status_route_reuses_authentication_and_origin_restrictions(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			for token in (None, 'wrong-token'):
				with self.subTest(token=token):
					self.assertEqual(401, self._request_error_at(
						base_url, 'GET', '/v1/status', token=token))
			self.assertEqual(403, self._request_error_at(
				base_url, 'GET', '/v1/status',
				headers={'Origin': 'https://example.test'}))
			actions.get_status_snapshot.assert_not_called()
		finally:
			server.stop()

	def test_status_route_is_disabled_with_automation(self):
		actions = MagicMock(spec=AutomationActions)
		server = ScriptingServer(self.server._config, self.TOKEN,
			self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual(403, self._request_error_at(
				base_url, 'GET', '/v1/status'))
			actions.get_status_snapshot.assert_not_called()
		finally:
			server.stop()

	def test_listing_route_returns_readout_and_validates_pane(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		actions.get_listing_readout.return_value = ListingReadout(
			'file:///fixture', 2,
			('file:///fixture/a', 'file:///fixture/b'))
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual({
				'pane': 0, 'path': 'file:///fixture', 'row_count': 2,
				'samples': ['file:///fixture/a', 'file:///fixture/b'],
			}, self._request_at(base_url, 'GET', '/v1/listing'))
			self.assertEqual(400, self._request_error_at(
				base_url, 'GET', '/v1/listing?pane=bad'))
			self.assertEqual(401, self._request_error_at(
				base_url, 'GET', '/v1/listing', token=None))
		finally:
			server.stop()
		actions.get_listing_readout.assert_called_once_with(0)

	def test_enabled_automation_routes_dispatch_and_return_binary_screenshot(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		actions.get_visible_files.return_value = ['file:///a.txt']
		actions.screenshot_png.return_value = b'png-data'
		actions.screen_png.return_value = b'screen-png-data'
		actions.native_windows.return_value = {'screens': [], 'windows': []}
		actions.close_native_windows.return_value = 2
		actions.drop_files.return_value = DropResult(
			True, 'copy', 'file:///destination')
		actions.drag_files.return_value = DropResult(
			True, 'move', 'file:///destination')
		actions.get_dialog.return_value = {
			'type': 'MessageBox', 'title': 'Confirm', 'text': 'Continue?',
			'buttons': ['&Yes', '&No'],
		}
		actions.get_viewer.return_value = {
			'type': 'PaneVideoView',
			'playback': {
				'loaded': True, 'paused': False,
				'position': 12.5, 'duration': 30.0,
			},
			'terminal': {
				'shell_pid': 42, 'cwd': None,
				'columns': 80, 'lines': 24,
				'cursor_column': 2, 'cursor_row': 23,
				'rows': ['prompt 雪'], 'truncated': False,
			},
		}
		actions.resize_window.return_value = WindowSize(
			1280, 768, 1920, 1080, 0)
		actions.hover_at.return_value = {
			'widget': 'QWidget', 'tooltip': None,
		}
		link_capture = MagicMock(spec=LinkCapture)
		link_capture.snapshot.return_value = {
			'opened_urls': ['https://example.test/help'],
			'status_messages': [],
		}
		server = ScriptingServer(
			config, self.TOKEN, self.actions, actions, link_capture)
		server.start()
		link_capture.install.assert_called_once_with()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual(link_capture.snapshot.return_value,
				self._request_at(base_url, 'GET', '/v1/links'))
			self.assertEqual(
				{'pane': 0, 'files': ['file:///a.txt']},
				self._request_at(base_url, 'GET', '/v1/files?pane=0'),
			)
			self.assertEqual({'ok': True}, self._request_at(
				base_url, 'POST', '/v1/keys', {'keys': ['Ctrl+P'], 'text': 'x'},
			))
			self.assertEqual({'ok': True}, self._request_at(
				base_url, 'POST', '/v1/keys', {'key_down': 'Shift'},
			))
			self.assertEqual({'ok': True}, self._request_at(
				base_url, 'POST', '/v1/keys', {'key_up': 'Shift'},
			))
			self.assertEqual({'ok': True}, self._request_at(
				base_url, 'POST', '/v1/click', {'x': 10, 'y': 20},
			))
			self.assertEqual({'ok': True}, self._request_at(
				base_url, 'POST', '/v1/drag', {
					'x': 1, 'y': 2, 'to_x': 3, 'to_y': 4,
				},
			))
			with TemporaryDirectory() as directory:
				source = Path(directory, 'source.txt')
				source.write_text('drop fixture', encoding='utf-8')
				self.assertEqual({
					'ok': True, 'accepted': True, 'drop_action': 'copy',
					'dest': 'file:///destination',
				}, self._request_at(base_url, 'POST', '/v1/drop', {
					'pane': 0, 'files': [str(source)], 'action': 'copy',
				}))
				actions.drop_files.assert_called_once_with(DropRequest(
					0, [str(source)], None, 'copy'))
				self.assertEqual({
					'ok': True, 'accepted': True, 'drop_action': 'move',
					'dest': 'file:///destination',
				}, self._request_at(base_url, 'POST', '/v1/drag-files', {
					'source_pane': 0, 'files': ['file:///source.txt'],
					'pane': 1, 'action': 'move',
				}))
				actions.drag_files.assert_called_once_with(PaneDragRequest(
					0, ['file:///source.txt'], 1, None, 'move'))
			self.assertEqual({'ok': True, 'widget': 'QWidget', 'tooltip': None},
				self._request_at(
					base_url, 'POST', '/v1/hover', {'x': 30, 'y': 40},
				))
			self.assertEqual({
				'ok': True, 'width': 1280, 'height': 768,
				'available_width': 1920, 'available_height': 1080,
				'screen_index': 0, 'hwnd': None,
			}, self._request_at(
				base_url, 'POST', '/v1/window', {
					'width': 1280, 'height': 800,
				}))
			self.assertEqual((200, 'image/png', b'png-data'), self._binary_at(
				base_url, '/v1/screenshot'))
			self.assertEqual((200, 'image/png', b'screen-png-data'), self._binary_at(
				base_url, '/v1/screenshot?scope=screen'))
			self.assertEqual({'screens': [], 'windows': []}, self._request_at(
				base_url, 'GET', '/v1/native-windows'))
			self.assertEqual({'closed': 2}, self._request_at(
				base_url, 'POST', '/v1/native-windows/close', {}))
			self.assertEqual({
				'dialog': actions.get_dialog.return_value,
			}, self._request_at(base_url, 'GET', '/v1/dialog'))
			self.assertEqual({
				'pane': 1, 'viewer': actions.get_viewer.return_value,
			}, self._request_at(base_url, 'GET', '/v1/viewer?pane=1'))
			actions.send_keys.assert_called_once_with(['Ctrl+P'])
			actions.key_down.assert_called_once_with('Shift')
			actions.key_up.assert_called_once_with('Shift')
			actions.type_text.assert_called_once_with('x')
			actions.click_at.assert_called_once_with(10, 20, 'left', False)
			actions.drag_at.assert_called_once_with(QPoint(1, 2), QPoint(3, 4))
			actions.hover_at.assert_called_once_with(30, 40)
			actions.get_dialog.assert_called_once_with()
			actions.get_viewer.assert_called_once_with(1)
			actions.resize_window.assert_called_once_with(1280, 800)
			actions.screen_png.assert_called_once_with()
			actions.native_windows.assert_called_once_with()
			actions.close_native_windows.assert_called_once_with()
		finally:
			server.stop()
		link_capture.uninstall.assert_called_once_with()

	def test_link_capture_is_not_installed_when_automation_is_disabled(self):
		link_capture = MagicMock(spec=LinkCapture)
		server = ScriptingServer(
			self.server._config, self.TOKEN, self.actions,
			link_capture=link_capture)
		server.start()
		link_capture.install.assert_not_called()
		server.stop()
		link_capture.uninstall.assert_not_called()
		unstarted_capture = MagicMock(spec=LinkCapture)
		unstarted_server = ScriptingServer(
			self.server._config, self.TOKEN, self.actions,
			link_capture=unstarted_capture)
		unstarted_server.stop()
		unstarted_capture.uninstall.assert_not_called()

	def test_unknown_screen_is_a_bad_request_with_available_count(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		actions.resize_window.side_effect = UnknownScreen(1)
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual(400, self._request_error_at(
				base_url, 'POST', '/v1/window', {
					'width': 1280, 'height': 768, 'screen': 1,
				}))
			actions.resize_window.assert_called_once_with(
				1280, 768, screen=1)
		finally:
			server.stop()

	def test_click_accepts_middle_button_and_rejects_others(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual({'ok': True}, self._request_at(
				base_url, 'POST', '/v1/click',
				{'x': 10, 'y': 5, 'button': 'middle'}))
			self.assertEqual({'ok': True}, self._request_at(
				base_url, 'POST', '/v1/click',
				{'pane': 0, 'file': 'file:///a.txt', 'button': 'middle'}))
			request = Request(
				base_url + '/v1/click',
				data=json.dumps({'x': 1, 'y': 2, 'button': 'wheel'}).encode(),
				headers=self._headers(), method='POST',
			)
			with self.assertRaises(HTTPError) as caught:
				urlopen(request, timeout=3)
			self.assertEqual(400, caught.exception.code)
			self.assertIn(
				'left, right or middle', caught.exception.read().decode())
			actions.click_at.assert_called_once_with(10, 5, 'middle', False)
			actions.click_file.assert_called_once_with(
				0, 'file:///a.txt', 'middle', False)
		finally:
			server.stop()

	def test_automation_rejects_bad_bodies_unknown_files_and_bad_panes(self):
		config = replace(
			ScriptingApiConfig.from_settings(_Settings({})), port=0,
			automation=True,
		)
		actions = MagicMock(spec=AutomationActions)
		actions.click_file.side_effect = UnknownFile('missing')
		actions.get_visible_files.side_effect = InvalidPane('out of range')
		actions.get_viewer.side_effect = InvalidPane('out of range')
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		try:
			base_url = 'http://127.0.0.1:%s' % server.port
			self.assertEqual(400, self._request_error_at(
				base_url, 'POST', '/v1/keys', {'keys': 'Ctrl+P'}))
			for payload in (
				{'key_down': 'A'}, {'key_up': 'Return'},
				{'key_down': 1}, {'key_up': None},
			):
				with self.subTest(keys_payload=payload):
					self.assertEqual(400, self._request_error_at(
						base_url, 'POST', '/v1/keys', payload))
			self.assertEqual(400, self._request_error_at(
				base_url, 'POST', '/v1/drop', {
					'pane': 0, 'files': ['not-an-existing-absolute-file'],
				}))
			self.assertEqual(400, self._request_error_at(
				base_url, 'POST', '/v1/drag-files', {
					'source_pane': 0, 'files': [], 'pane': 1,
				}))
			actions.drag_files.side_effect = UnknownFile('missing')
			self.assertEqual(404, self._request_error_at(
				base_url, 'POST', '/v1/drag-files', {
					'source_pane': 0, 'files': ['file:///missing.txt'], 'pane': 1,
				}))
			actions.drag_files.side_effect = FileListHidden('hidden')
			self.assertEqual(409, self._request_error_at(
				base_url, 'POST', '/v1/drag-files', {
					'source_pane': 0, 'files': ['file:///source.txt'], 'pane': 1,
				}))
			self.assertEqual(400, self._request_error_at(
				base_url, 'POST', '/v1/drag', {
					'x': 1, 'y': 2, 'to_x': True, 'to_y': 4,
				}))
			for value in (True, -100001, 100001, '1'):
				self.assertEqual(400, self._request_error_at(
					base_url, 'POST', '/v1/window', {
						'width': 1280, 'height': 768, 'x': value,
					}))
			self.assertEqual(400, self._request_error_at(
				base_url, 'POST', '/v1/window', {
					'width': 1280, 'height': 768, 'screen': 1, 'y': 2,
				}))
			for payload in ({}, {'x': True, 'y': 2}, {'x': 1, 'y': '2'}):
				with self.subTest(hover_payload=payload):
					self.assertEqual(400, self._request_error_at(
						base_url, 'POST', '/v1/hover', payload))
			for payload in (
				{}, {'width': 199, 'height': 768}, {'width': 10001, 'height': 768},
				{'width': 1280, 'height': 199}, {'width': 1280, 'height': 10001},
				{'width': '1280', 'height': 768}, {'width': True, 'height': 768},
			):
				with self.subTest(payload=payload):
					self.assertEqual(400, self._request_error_at(
						base_url, 'POST', '/v1/window', payload))
			actions.drag_at.side_effect = UnsafeDrag(
				'Drags may not start on a file list.')
			self.assertEqual(400, self._request_error_at(
				base_url, 'POST', '/v1/drag', {
					'x': 1, 'y': 2, 'to_x': 3, 'to_y': 4,
				}))
			self.assertEqual(404, self._request_error_at(
				base_url, 'POST', '/v1/click', {'pane': 0, 'file': 'file:///x'}))
			self.assertEqual(400, self._request_error_at(
				base_url, 'GET', '/v1/files?pane=nope'))
			self.assertEqual(400, self._request_error_at(
				base_url, 'GET', '/v1/viewer?pane=9'))
			self.assertEqual(401, self._request_error_at(
				base_url, 'GET', '/v1/files', token=None))
			actions.resize_window.assert_not_called()
			actions.hover_at.assert_not_called()
		finally:
			server.stop()

	def _request(self, method, path, payload=None, token=TOKEN, headers=None):
		return self._request_at(self.base_url, method, path, payload, token, headers)

	def _request_at(
		self, base_url, method, path, payload=None, token=TOKEN, headers=None,
	):
		body = None if payload is None else json.dumps(payload).encode('utf-8')
		request_headers = self._headers(token)
		request_headers.update(headers or {})
		request = Request(
			base_url + path, data=body, headers=request_headers,
			method=method,
		)
		with urlopen(request, timeout=3) as response:
			return json.loads(response.read().decode('utf-8'))

	def _request_error(self, method, path, payload=None, token=TOKEN, headers=None):
		return self._request_error_at(
			self.base_url, method, path, payload, token, headers,
		)

	def _request_error_at(
		self, base_url, method, path, payload=None, token=TOKEN, headers=None,
	):
		body = None if payload is None else json.dumps(payload).encode('utf-8')
		request_headers = self._headers(token)
		request_headers.update(headers or {})
		request = Request(
			base_url + path, data=body, headers=request_headers,
			method=method,
		)
		with self.assertRaises(HTTPError) as caught:
			urlopen(request, timeout=3)
		return caught.exception.code

	def _raw_error(self, method, path, body):
		request = Request(
			self.base_url + path, data=body, headers=self._headers(), method=method,
		)
		with self.assertRaises(HTTPError) as caught:
			urlopen(request, timeout=3)
		return caught.exception.code

	def _headers(self, token=TOKEN):
		headers = {}
		if token is not None:
			headers['Authorization'] = 'Bearer ' + token
		return headers

	def _binary_at(self, base_url, path):
		request = Request(base_url + path, headers=self._headers())
		with urlopen(request, timeout=3) as response:
			return (
				response.status, response.headers.get('Content-Type'), response.read(),
			)


class _Settings:
	def __init__(self, values):
		self._values = values

	def get(self, key, default):
		return self._values.get(key, default)
