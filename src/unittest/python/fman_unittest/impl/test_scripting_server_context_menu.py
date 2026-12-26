"""Test the scripting server's context-menu routes."""

from dataclasses import replace
import json
from unittest.mock import MagicMock
from urllib.error import HTTPError

from fman.impl.scripting.automation import AutomationActions
from fman.impl.scripting.context_menu import (
	ContextMenuLeaf, ContextMenuSnapshot, ContextMenuUnavailable,
)
from fman.impl.scripting.server import ScriptingServer
from fman_unittest.impl.scripting_server_case import ScriptingServerCase


class ScriptingServerContextMenuTest(ScriptingServerCase):
	def test_context_menu_routes_serialize_read_and_delegate_choice(self) -> None:
		base_url, actions = self._context_menu_server()
		menu_id, action_id = 'menu-token', ' action-token '
		actions.get_context_menu.return_value = ContextMenuSnapshot(menu_id, (
			ContextMenuLeaf(action_id, 'Rename', ('File', 'Rename'), True, True),
			ContextMenuLeaf('unavailable', 'Delete', ('Delete',), False, False),
		))
		self.assertEqual({
			'menu_id': menu_id, 'actions': [
				{'action_id': action_id, 'caption': 'Rename',
					'path': ['File', 'Rename'], 'enabled': True, 'visible': True},
				{'action_id': 'unavailable', 'caption': 'Delete',
					'path': ['Delete'], 'enabled': False, 'visible': False},
			],
		}, self._request_at(base_url, 'GET', '/v1/context-menu'))
		actions.get_context_menu.assert_called_once_with()
		actions.choose_context_menu.assert_not_called()
		self.assertEqual({'ok': True}, self._request_at(
			base_url, 'POST', '/v1/context-menu/choose',
			{'menu_id': menu_id, 'action_id': action_id}))
		actions.choose_context_menu.assert_called_once_with(menu_id, action_id)

	def test_context_menu_rejects_malformed_choices_before_delegating(self) -> None:
		base_url, actions = self._context_menu_server()
		path = '/v1/context-menu/choose'
		for payload in ([], 'menu-token', {}, {'menu_id': 'menu-token'},
				{'action_id': 'action-token'}):
			with self.subTest(payload=payload):
				self.assertEqual(400, self._request_error_at(
					base_url, 'POST', path, payload))
		for field in ('menu_id', 'action_id'):
			for value in (None, '', ' \t', False, 7, [], {}):
				with self.subTest(field=field, value=value):
					payload = {'menu_id': 'menu-token', 'action_id': 'action-token'}
					payload[field] = value
					self.assertEqual(400, self._request_error_at(
						base_url, 'POST', path, payload))
		actions.choose_context_menu.assert_not_called()

	def test_context_menu_refusals_return_conflict_with_detail(self) -> None:
		base_url, actions = self._context_menu_server()
		for method, path, payload, action, message in (
			('GET', '/v1/context-menu', None, actions.get_context_menu,
				'No fman file-view context menu is open.'),
			('POST', '/v1/context-menu/choose',
				{'menu_id': 'old', 'action_id': 'old'}, actions.choose_context_menu,
				'The context menu snapshot is stale. Read the menu again.'),
		):
			with self.subTest(method=method):
				action.side_effect = ContextMenuUnavailable(message)
				with self.assertRaises(HTTPError) as caught:
					self._request_at(base_url, method, path, payload)
				with caught.exception as response:
					self.assertEqual(409, response.code)
					self.assertEqual({'error': message}, json.load(response))

	def test_context_menu_routes_require_authentication_and_automation(self) -> None:
		enabled, enabled_actions = self._context_menu_server()
		disabled, disabled_actions = self._context_menu_server(automation=False)
		for method, path, payload in (
			('GET', '/v1/context-menu', None),
			('POST', '/v1/context-menu/choose',
				{'menu_id': 'menu-token', 'action_id': 'action-token'}),
		):
			with self.subTest(method=method):
				self.assertEqual(401, self._request_error_at(
					enabled, method, path, payload, token=None))
				self.assertEqual(403, self._request_error_at(
					enabled, method, path, payload,
					headers={'Origin': 'https://example.test'}))
				self.assertEqual(403, self._request_error_at(
					disabled, method, path, payload))
		for actions in (enabled_actions, disabled_actions):
			actions.get_context_menu.assert_not_called()
			actions.choose_context_menu.assert_not_called()

	def _context_menu_server(self, automation: bool = True) -> tuple[str, MagicMock]:
		config = replace(self.server._config, automation=automation)
		actions = MagicMock(spec=AutomationActions)
		server = ScriptingServer(config, self.TOKEN, self.actions, actions)
		server.start()
		self.addCleanup(server.stop)
		return 'http://127.0.0.1:%s' % server.port, actions
