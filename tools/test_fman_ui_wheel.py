"""Exercise wheel parsing and the selected fixture session's input fence."""

from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from parser import parser


_WHEEL = ('wheel', '--x', '10', '--y', '20', '--session', 'fixture')


class WheelDriverTest(TestCase):
	def test_wheel_defaults_and_signed_bounds(self) -> None:
		args = parser().parse_args(_WHEEL)
		self.assertEqual(
			(10, 20, 'fixture', 1, 500),
			(args.x, args.y, args.session, args.steps, args.settle),
		)
		for steps in (-100, -1, 1, 100):
			for settle in (0, 10000):
				args = parser().parse_args(
					[*_WHEEL, '--steps', str(steps), '--settle', str(settle)])
				self.assertEqual((steps, settle), (args.steps, args.settle))

	def test_invalid_arguments_never_select_a_session_or_send_input(self) -> None:
		invalid = (
			_WHEEL[:1] + _WHEEL[3:],
			_WHEEL[:3] + _WHEEL[5:],
			_WHEEL[:5],
			(*_WHEEL, '--x', '1.5'),
			(*_WHEEL, '--y', 'true'),
			(*_WHEEL, '--steps', '1.5'),
			(*_WHEEL, '--steps', '-101'),
			(*_WHEEL, '--steps', '101'),
			(*_WHEEL, '--steps', '0'),
			(*_WHEEL, '--settle', '-1'),
			(*_WHEEL, '--settle', '10001'),
		)
		with patch.object(fman_ui, '_read_current') as select, \
			patch.object(fman_ui, '_api') as api, redirect_stderr(StringIO()):
			for argv in invalid:
				with self.subTest(argv=argv), self.assertRaises(SystemExit) as error:
					fman_ui.main(argv)
				self.assertEqual(2, error.exception.code)
		select.assert_not_called()
		api.assert_not_called()

	def setUp(self) -> None:
		temp = TemporaryDirectory()
		self.addCleanup(temp.cleanup)
		root = Path(temp.name).resolve() / 'fixture'
		self.session = {
			'profile': str(root / 'profile'), 'left': str(root / 'left'),
			'right': str(root / 'right'), 'session_id': 'fixture',
		}
		self.fixture_paths = [
			(root / 'left').as_uri(), (root / 'right').as_uri()]
		self.outside = (root.parent / 'unrelated').as_uri()

	def _mock_api(self, second_path: str) -> Mock:
		return Mock(side_effect=[
			{'panes': [
				{'path': self.fixture_paths[0]}, {'path': second_path},
			]},
			{'ok': True},
		])

	def test_wheel_checks_fixtures_then_posts_to_selected_session(self) -> None:
		api = self._mock_api(self.fixture_paths[1])
		args = parser().parse_args([*_WHEEL, '--steps', '-2', '--settle', '0'])
		with (
			patch.object(fman_ui, '_api', api),
			patch.object(fman_ui, '_read_current', return_value=self.session) as select,
			patch.object(fman_ui, '_settle') as settle,
		):
			self.assertEqual({'ok': True}, fman_ui._run(args))
		select.assert_called_once_with('fixture')
		self.assertEqual([
			call(self.session, 'GET', '/v1/state'),
			call(self.session, 'POST', '/v1/wheel', {'x': 10, 'y': 20, 'steps': -2}),
		], api.call_args_list)
		settle.assert_called_once_with(0)

	def test_wheel_refuses_an_outside_pane_or_drive_overview(self) -> None:
		args = parser().parse_args(_WHEEL)
		for path, message in (
			(self.outside, 'outside the session fixtures'),
			('drives://', 'Drive overview'),
		):
			api = self._mock_api(path)
			with self.subTest(path=path), patch.object(fman_ui, '_api', api), \
				patch.object(fman_ui, '_read_current', return_value=self.session), \
				self.assertRaisesRegex(RuntimeError, message):
				fman_ui._run(args)
			api.assert_called_once_with(self.session, 'GET', '/v1/state')

	def test_key_up_keeps_its_existing_route_for_cleanup(self) -> None:
		api = self._mock_api(self.fixture_paths[1])
		args = parser().parse_args(
			['key-up', 'Ctrl', '--session', 'fixture', '--settle', '0'])
		with patch.object(fman_ui, '_api', api), \
			patch.object(fman_ui, '_read_current', return_value=self.session), \
			patch.object(fman_ui, '_settle'):
			fman_ui._run(args)
		self.assertEqual([
			call(self.session, 'GET', '/v1/state'),
			call(self.session, 'POST', '/v1/keys', {'key_up': 'Ctrl'}),
		], api.call_args_list)
