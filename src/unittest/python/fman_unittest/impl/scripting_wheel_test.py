"""Check validation, access controls and actual Qt wheel event delivery."""

from dataclasses import replace
import json
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PyQt5.QtCore import QEvent, QObject, QPoint, Qt
from PyQt5.QtWidgets import QApplication, QTableView, QWidget

from fman.impl.scripting.automation import AutomationActions
from fman.impl.scripting.config import ScriptingApiConfig
from fman.impl.scripting.server import ScriptingServer
from fman.impl.scripting.wheel_input import WheelRequest


_PATH = '/v1/wheel'
_TOKEN = 'fixture-token'
_POINT = {'x': 12, 'y': 34}


class WheelRouteTest(TestCase):
	def setUp(self) -> None:
		self.actions = Mock(spec=AutomationActions)
		self.config = replace(
			ScriptingApiConfig.from_settings({}), port=0, automation=True)

	def _start(self, config: ScriptingApiConfig) -> None:
		server = ScriptingServer(config, _TOKEN, None, self.actions)
		self.addCleanup(server.stop)
		server.start()
		self.url = f'http://127.0.0.1:{server.port}{_PATH}'

	def _request(
		self, payload: dict[str, object], token: str | None = _TOKEN,
		origin: str | None = None,
	) -> dict[str, object]:
		headers = {'Content-Type': 'application/json'}
		if token is not None:
			headers['Authorization'] = f'Bearer {token}'
		if origin is not None:
			headers['Origin'] = origin
		request = Request(self.url, json.dumps(payload).encode('utf-8'), headers)
		with urlopen(request, timeout=3) as response:
			return json.load(response)

	def _assert_error(
		self, status: int, payload: dict[str, object], **options: str | None,
	) -> None:
		with self.assertRaises(HTTPError) as error:
			self._request(payload, **options)
		with error.exception as response:
			self.assertEqual(status, response.code)
			self.assertIn('error', json.load(response))

	def test_wheel_accepts_default_and_explicit_signed_steps(self) -> None:
		self._start(self.config)
		self.assertEqual({'ok': True}, self._request(_POINT))
		self.assertEqual({'ok': True}, self._request({**_POINT, 'steps': -100}))
		self.assertEqual(
			[WheelRequest(12, 34), WheelRequest(12, 34, -100)],
			[request.args[0] for request in self.actions.wheel_at.call_args_list],
		)

	def test_bad_payloads_send_no_wheel_input(self) -> None:
		self._start(self.config)
		bad_payloads = [{'x': 12}, {'y': 34}]
		bad_payloads.extend(
			{**_POINT, field: value}
			for field in ('x', 'y', 'steps')
			for value in (True, '1', 1.5, None)
		)
		bad_payloads.extend({**_POINT, 'steps': value} for value in (0, 101, -101))
		for payload in bad_payloads:
			with self.subTest(payload=payload):
				self._assert_error(400, payload)
		self.assertEqual([], self.actions.mock_calls)

	def test_invalid_window_point_is_reported_as_bad_request(self) -> None:
		self._start(self.config)
		self.actions.wheel_at.side_effect = ValueError('outside the target window')
		self._assert_error(400, _POINT)

	def test_authorization_and_origin_checks_send_no_wheel_input(self) -> None:
		self._start(self.config)
		for token in (None, 'incorrect'):
			self._assert_error(401, _POINT, token=token)
		self._assert_error(403, _POINT, origin='https://example.test')
		with patch.object(ScriptingApiConfig, 'is_client_allowed', return_value=False):
			self._assert_error(403, _POINT)
		self.assertEqual([], self.actions.mock_calls)

	def test_disabled_automation_sends_no_wheel_input(self) -> None:
		self._start(replace(self.config, automation=False))
		self._assert_error(403, _POINT)
		self.assertEqual([], self.actions.mock_calls)


class _WheelEvents(QObject):
	def __init__(self) -> None:
		super().__init__()
		self.events = []

	def eventFilter(self, watched: QObject, event: QEvent) -> bool:
		if event.type() == QEvent.Wheel:
			self.events.append((
				event.position().toPoint(), event.globalPosition().toPoint(),
				event.pixelDelta(), event.angleDelta(), event.buttons(),
				event.modifiers(),
			))
			return True
		return False


class WheelDeliveryTest(TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def setUp(self) -> None:
		self.window = QWidget()
		self.window.resize(300, 240)
		view = QTableView(self.window)
		view.setGeometry(20, 15, 225, 160)
		self.viewport = view.viewport()
		self.capture = _WheelEvents()
		self.viewport.installEventFilter(self.capture)
		self.window.show()
		self.addCleanup(self.window.close)
		self.addCleanup(self.window.deleteLater)
		self.app.processEvents()
		self.actions = AutomationActions(self.window, None)

	def test_delivers_one_event_per_notch_in_child_and_global_coordinates(self) -> None:
		local = QPoint(12, 18)
		point = self.viewport.mapTo(self.window, local)
		self.actions.key_down('Ctrl')
		self.actions.key_down('Shift')
		self.actions.wheel_at(WheelRequest(point.x(), point.y(), 2))
		self.actions.wheel_at(WheelRequest(point.x(), point.y(), -1))
		self.assertEqual([
			(local, self.viewport.mapToGlobal(local), QPoint(), QPoint(0, angle),
			 Qt.NoButton, Qt.ControlModifier | Qt.ShiftModifier)
			for angle in (120, 120, -120)
		], self.capture.events)

	def test_releasing_ctrl_affects_only_its_automation_instance(self) -> None:
		point = self.viewport.mapTo(self.window, QPoint(12, 18))
		request = WheelRequest(point.x(), point.y())
		other = AutomationActions(self.window, None)
		other.key_down('Ctrl')
		self.actions.wheel_at(request)
		self.actions.key_down('Ctrl')
		self.actions.wheel_at(request)
		self.actions.key_up('Ctrl')
		self.actions.wheel_at(request)
		other.wheel_at(request)
		self.assertEqual(
			[Qt.NoModifier, Qt.ControlModifier, Qt.NoModifier, Qt.ControlModifier],
			[event[-1] for event in self.capture.events],
		)

	def test_outside_window_coordinates_send_no_event(self) -> None:
		for x, y in (
			(-1, 0), (0, -1), (300, 0), (0, 240), (1 << 40, 0),
		):
			with self.subTest(x=x, y=y), self.assertRaisesRegex(ValueError, 'outside'):
				self.actions.wheel_at(WheelRequest(x, y))
		self.assertEqual([], self.capture.events)
