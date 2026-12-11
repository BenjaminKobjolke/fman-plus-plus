from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import guards


class GuardRegressionTest(TestCase):
	def setUp(self):
		self.session = {
			'profile': '/session/profile', 'left': '/left', 'right': '/right',
			'virtual_phone': {
				'device_name': 'Virtual Phone', 'mtp_root': 'mtp://Virtual%20Phone',
			},
		}
		self.roots = [
			'file:///session', 'file:///left', 'file:///right',
			'mtp://Virtual%20Phone',
		]

	def test_overview_allows_only_declared_phone_urls_from_target_pane(self):
		for pane, file in ((0, 'Virtual Phone'),
				(1, 'drives://Virtual Phone')):
			state = {'panes': [
				{'path': 'file:///left'}, {'path': 'drives://'},
			] if pane else [
				{'path': 'drives://'}, {'path': 'file:///right'},
			]}
			with self.subTest(pane=pane, file=file):
				guards.check_inside_fixtures(state, self.roots,
					SimpleNamespace(action='click', file=file, pane=pane, double=True),
					self.session)

	def test_overview_phone_click_rejects_bad_metadata_other_names_and_coordinates(self):
		for session in (
			{}, {**self.session, 'virtual_phone': {}},
			{**self.session, 'virtual_phone': {
				'device_name': [], 'mtp_root': 'mtp://Virtual%20Phone'}},
			{**self.session, 'virtual_phone': {'device_name': 'Virtual Phone'}},
			{**self.session, 'virtual_phone': {
				'device_name': 'Virtual Phone', 'mtp_root': 'mtp://Other%20Phone'}},
		):
			with self.subTest(session=session), self.assertRaises(RuntimeError):
				guards.check_inside_fixtures({'panes': [{'path': 'drives://'}]}, [],
					SimpleNamespace(action='click', file='Virtual Phone', pane=0,
						double=True), session)
		for buttons in ({}, {'double': True, 'right': True},
				{'double': True, 'middle': True}):
			with self.subTest(buttons=buttons), self.assertRaises(RuntimeError):
				guards.check_inside_fixtures({'panes': [{'path': 'drives://'}]},
					self.roots, SimpleNamespace(action='click', file='Virtual Phone',
						pane=0, **buttons), self.session)
		for file in ('Personal Phone', 'drives://Virtual Phone/sub',
				'Virtual Phone/../Other', 'Virtual Phone!', 'drives://C:'):
			with self.subTest(file=file), self.assertRaises(RuntimeError):
				guards.check_inside_fixtures({'panes': [{'path': 'drives://'}]},
					self.roots, SimpleNamespace(action='click', file=file, pane=0,
						double=True), self.session)
		for args in (
			SimpleNamespace(action='click', file='Virtual Phone', pane=0, double=True),
			SimpleNamespace(action='click', file=None, x=1, y=2),
		):
			with self.subTest(args=args), self.assertRaises(RuntimeError):
				guards.check_inside_fixtures({'panes': [
					{'path': 'file:///left'}, {'path': 'drives://'},
				]}, self.roots, args, self.session)

	def test_clipboard_check_requires_requested_fixture_pane(self):
		state = {'panes': [{'path': 'file:///left'}]}
		guards.check_inside_fixtures(state, self.roots,
			SimpleNamespace(action='clipboard-check', pane=0), self.session)
		for invalid_state, pane in (
			({'panes': [{'path': 'drives://'}]}, 0), (state, 1),
			({'panes': [{'path': 'file:///outside'}]}, 0),
		):
			with self.subTest(pane=pane), self.assertRaises(RuntimeError):
				guards.check_inside_fixtures(invalid_state, self.roots,
					SimpleNamespace(action='clipboard-check', pane=pane),
					self.session)
