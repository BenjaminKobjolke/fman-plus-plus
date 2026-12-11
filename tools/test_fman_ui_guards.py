from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import guards


class GuardsTest(TestCase):
	def test_is_inside_accepts_file_and_archive_urls(self):
		self.assertTrue(guards.is_inside('file://D:/s/left/x', [r'D:\s']))
		self.assertTrue(guards.is_inside('file:///D:/s/left/x', [r'D:\s']))
		self.assertTrue(guards.is_inside('file://d:/S/LEFT/x', [r'D:\s']))
		self.assertTrue(guards.is_inside(
			'zip://D:/s/left/a.zip/inner', [r'D:\s']))

	def test_is_inside_rejects_sibling_drive_urls_and_missing_path(self):
		for url in (
			'file://D:/DigitalOcean', 'file://D:/s-other', 'drives://', None,
		):
			with self.subTest(url=url):
				self.assertFalse(guards.is_inside(url, [r'D:\s']))

	def test_is_inside_accepts_declared_remote_url_roots(self):
		for url in (
			'ftp://ftp-fixture/', 'ftp://ftp-fixture',
			'ftp://ftp-fixture/sub/x', 'FTP://FTP-Fixture/x',
		):
			with self.subTest(url=url):
				self.assertTrue(guards.is_inside(url, ['ftp://ftp-fixture/']))

	def test_is_inside_rejects_remote_urls_outside_declared_url_root(self):
		for url in (
			'ftp://ftp-fixture-evil/', 'ftp://other/',
			'sftp://ftp-fixture/', 'ftp://ftp-fixture/../other',
			'file://ftp-fixture/x',
		):
			with self.subTest(url=url):
				self.assertFalse(guards.is_inside(url, ['ftp://ftp-fixture/']))

	def test_is_inside_does_not_accept_remote_urls_from_local_roots(self):
		self.assertFalse(guards.is_inside('ftp://ftp-fixture/', [r'D:\s']))

	def test_is_inside_uses_temporary_path_roots(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			child = root / 'left' / 'x'
			self.assertTrue(guards.is_inside(child.as_uri(), [root]))
			self.assertFalse(guards.is_inside(
				(root.parent / 'session-other' / 'x').as_uri(), [root]))

	def test_check_inside_fixtures_reports_first_outside_pane(self):
		with self.assertRaisesRegex(RuntimeError, r'Pane 1.*drives://'):
			guards.check_inside_fixtures({
				'panes': [{'path': 'file://D:/s/left'},
					{'path': 'drives://'}],
			}, [r'D:\s'])

	def test_show_volumes_from_fixture_and_safe_overview_actions_are_allowed(self):
		state = {'panes': [{'path': 'file://D:/s/left'}]}
		guards.check_inside_fixtures(state, [r'D:\s'],
			SimpleNamespace(action='command', name='show_volumes'))
		for args in (
			SimpleNamespace(action='command', name='move_cursor_down'),
			SimpleNamespace(action='command', name='show_explorer_properties'),
			SimpleNamespace(action='command', name='go_back'),
			SimpleNamespace(action='keys', chords=['Up', 'End']),
		):
			with self.subTest(args=args):
				guards.check_inside_fixtures(
					{'panes': [{'path': 'drives://'}]}, [], args)

	def test_drive_overview_rejects_return_and_subpaths(self):
		with self.assertRaisesRegex(RuntimeError, 'Drive overview allows only'):
			guards.check_inside_fixtures(
				{'panes': [{'path': 'drives://'}]}, [],
				SimpleNamespace(action='keys', chords=['Return']))
		with self.assertRaisesRegex(RuntimeError, 'outside'):
			guards.check_inside_fixtures(
				{'panes': [{'path': 'drives://C:'}]}, [],
				SimpleNamespace(action='command', name='move_cursor_down'))

	def test_check_inside_fixtures_rejects_missing_empty_and_malformed_panes(self):
		for state in ({}, {'panes': []}, {'panes': None},
				{'panes': [{}]}, {'panes': [None]}):
			with self.subTest(state=state), self.assertRaises(RuntimeError):
				guards.check_inside_fixtures(state, [r'D:\s'])

	def test_check_no_open_dialog_allows_none_and_progress_dialog(self):
		guards.check_no_open_dialog(None)
		guards.check_no_open_dialog({'type': 'QProgressDialog', 'text': 'Loading'})
		guards.check_no_open_dialog({'type': 'Overlay', 'text': 'Welcome'})

	def test_check_no_open_dialog_explains_how_to_answer_prompt(self):
		with self.assertRaisesRegex(
			RuntimeError, r'MessageBox.*Continue\?.*keys Return.*keys Escape'):
			guards.check_no_open_dialog({
				'type': 'MessageBox', 'text': 'Continue?',
			})

	def test_fence_roots_include_profile_parent_and_both_fixtures(self):
		self.assertEqual(
			[Path('/session'), Path('/left'), Path('/right')],
			guards.fence_roots({
				'profile': '/session/profile', 'left': '/left', 'right': '/right',
			}),
		)

	def test_fence_roots_include_network_share_only_when_present(self):
		session = {
			'profile': '/session/profile', 'left': '/left', 'right': '/right',
			'network_share_unc': r'\\localhost\D$\t\fman-ui\abc\share',
		}
		self.assertEqual(r'\\localhost\D$\t\fman-ui\abc\share',
			guards.fence_roots(session)[-1])
		session.pop('network_share_unc')
		self.assertEqual(3, len(guards.fence_roots(session)))

	def test_mapped_drive_fence_allows_only_the_declared_session_directory(self):
		session = {
			'profile': '/session/profile', 'left': '/left', 'right': '/right',
			'mapped_drive_root': 'X:\\',
		}
		roots = guards.fence_roots(session)
		self.assertEqual('X:\\', roots[-1])
		guards.check_inside_fixtures(
			{'panes': [{'path': 'file://X:/mapped_drive.txt'}]}, roots)
		for path in ('file://Y:/mapped_drive.txt',):
			with self.subTest(path=path), self.assertRaisesRegex(
				RuntimeError, 'outside the session fixtures'):
				guards.check_inside_fixtures({'panes': [{'path': path}]}, roots)

	def test_virtual_phone_fence_allows_only_session_device_and_mtp_tree(self):
		session = {
			'profile': '/session/profile', 'left': '/left', 'right': '/right',
			'virtual_phone': {
				'device_name': 'Virtual Phone',
				'mtp_root': 'mtp://Virtual%20Phone',
			},
		}
		roots = guards.fence_roots(session)
		guards.check_inside_fixtures({
			'panes': [{'path': 'mtp://Virtual%20Phone/Documents'}],
		}, roots)
		with self.assertRaisesRegex(RuntimeError, 'outside the session fixtures'):
			guards.check_inside_fixtures({
				'panes': [{'path': 'mtp://Another%20Phone/Documents'}],
			}, roots)
		guards.check_inside_fixtures(
			{'panes': [{'path': 'drives://'}]}, roots,
			SimpleNamespace(action='click', file='Virtual Phone', double=True),
			session)
		with self.assertRaisesRegex(RuntimeError, 'Drive overview allows only'):
			guards.check_inside_fixtures(
				{'panes': [{'path': 'drives://'}]}, roots,
				SimpleNamespace(action='click', file='Personal Phone'), session)
	def test_fence_roots_include_declared_remote_paths(self):
		session = {
			'profile': '/session/profile', 'left': '/left', 'right': '/right',
			'remote_paths': {
				'ftp': 'ftp://ftp-fixture/',
				'sftp': 'sftp://sftp-fixture/',
				'empty': '', 'invalid': None,
			},
		}
		self.assertEqual(
			[Path('/session'), Path('/left'), Path('/right'),
				'ftp://ftp-fixture/', 'sftp://sftp-fixture/'],
			guards.fence_roots(session),
		)
		session.pop('remote_paths')
		self.assertEqual(3, len(guards.fence_roots(session)))

	def test_check_inside_fixtures_accepts_remote_path_declared_by_session(self):
		session = {
			'profile': '/session/profile', 'left': '/left', 'right': '/right',
			'remote_paths': {'ftp': 'ftp://ftp-fixture/'},
		}
		guards.check_inside_fixtures({'panes': [
			{'path': 'file:///left'}, {'path': 'ftp://ftp-fixture/'},
		]}, guards.fence_roots(session))
		with self.assertRaisesRegex(RuntimeError, 'outside the session fixtures'):
			guards.check_inside_fixtures({'panes': [
				{'path': 'file:///left'}, {'path': 'ftp://ftp-fixture/'},
			]}, guards.fence_roots({key: value for key, value in session.items()
				if key != 'remote_paths'}))

	def test_drop_is_a_fenced_action(self):
		self.assertIn('drop', guards.FENCED_ACTIONS)
		self.assertIn('drag-file', guards.FENCED_ACTIONS)

	def test_guard_drop_sources_resolves_only_existing_session_files(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			profile = root / 'profile'
			profile.mkdir(parents=True)
			source = root / 'drop_source' / 'dropped.txt'
			source.parent.mkdir()
			source.write_text('fixture', encoding='utf-8')
			self.assertEqual([str(source.resolve())],
				guards.guard_drop_sources({'profile': str(profile)}, [str(source)]))

	def test_guard_drop_sources_rejects_outside_and_missing_files(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			profile = root / 'profile'
			profile.mkdir(parents=True)
			outside = Path(temp) / 'caller.txt'
			outside.write_text('caller data', encoding='utf-8')
			missing = root / 'missing.txt'
			for source in (outside, missing):
				with self.subTest(source=source), self.assertRaisesRegex(
					RuntimeError, 'inside the session'):
					guards.guard_drop_sources(
						{'profile': str(profile)}, [str(source)])

	def test_network_share_fence_allows_only_share_and_archive_contents(self):
		root = r'\\localhost\D$\t\fman-ui\abc\share'
		allowed = [
			'file:////localhost/D$/t/fman-ui/abc/share',
			'file:////localhost/D$/t/fman-ui/abc/share/folder',
			'zip:////localhost/D$/t/fman-ui/abc/share/a.zip/x',
		]
		for path in allowed:
			with self.subTest(path=path):
				guards.check_inside_fixtures({'panes': [{'path': path}]}, [root])
		for path in (
			'file:////localhost/D$/t/fman-ui/abc',
			'file:////localhost/D$/',
			'file:////otherhost/D$/t/fman-ui/abc/share',
		):
			with self.subTest(path=path), self.assertRaisesRegex(
					RuntimeError, 'outside'):
				guards.check_inside_fixtures({'panes': [{'path': path}]}, [root])

	def _session(self, temp):
		root = Path(temp) / 'session'
		left = root / 'left'
		right = root / 'right'
		left.mkdir(parents=True)
		right.mkdir()
		return {'profile': str(root / 'profile'), 'left': str(left),
			'right': str(right)}

	def test_guard_input_fences_every_mutating_action(self):
		with TemporaryDirectory() as temp:
			session = self._session(temp)
			for args in (
				SimpleNamespace(action='keys', chords=['A']),
				SimpleNamespace(action='type', text='hello'),
				SimpleNamespace(action='click', file=None, x=1, y=2),
				SimpleNamespace(action='drag', x=1, y=2, to_x=3, to_y=4),
				SimpleNamespace(action='drag-file', file=['inside.txt']),
				SimpleNamespace(action='command', name='new_folder',
					args_json='{}', pane=0),
			):
				with self.subTest(action=args.action):
					api = Mock(return_value={'panes': [
						{'path': 'file://D:/DigitalOcean'},
					]})
					with self.assertRaisesRegex(RuntimeError, 'outside'):
						guards.guard_input(session, args, api)
					self.assertEqual(1, api.call_count)
					self.assertEqual('/v1/state', api.call_args.args[2])

	def test_guard_input_exempts_only_the_single_escape_key(self):
		with TemporaryDirectory() as temp:
			session = self._session(temp)
			api = Mock(return_value={'ok': True})
			self.assertIsNone(guards.guard_input(
				session, SimpleNamespace(action='keys', chords=['Escape']), api))
			api.assert_not_called()

	def test_guard_input_checks_state_for_escape_with_another_key(self):
		with TemporaryDirectory() as temp:
			session = self._session(temp)
			api = Mock(return_value={'panes': [{'path': 'drives://'}]})
			with self.assertRaisesRegex(RuntimeError, 'Drive overview allows only'):
				guards.guard_input(session,
					SimpleNamespace(action='keys', chords=['Escape', 'A']), api)
			api.assert_called_once()

	def test_guard_input_checks_dialog_before_command(self):
		with TemporaryDirectory() as temp:
			session = self._session(temp)
			state = {'panes': [{'path': Path(session['left']).as_uri()}]}
			api = Mock(side_effect=[state, {'dialog': {
				'type': 'MessageBox', 'text': 'Confirm?'}}])
			with self.assertRaisesRegex(RuntimeError, 'Confirm'):
				guards.guard_input(session, SimpleNamespace(action='command'), api)
			self.assertEqual(['/v1/state', '/v1/dialog'],
				[call.args[2] for call in api.call_args_list])

	def test_guard_input_returns_state_for_file_click_and_ignores_read_actions(self):
		with TemporaryDirectory() as temp:
			session = self._session(temp)
			state = {'panes': [{'path': Path(session['left']).as_uri()}]}
			api = Mock(return_value=state)
			self.assertIs(state, guards.guard_input(
				session, SimpleNamespace(action='click'), api))
			api.assert_called_once_with(session, 'GET', '/v1/state')
			for action in ('state', 'files', 'dialog', 'screenshot'):
				with self.subTest(action=action):
					api.reset_mock()
					self.assertIsNone(guards.guard_input(
						session, SimpleNamespace(action=action), api))
					api.assert_not_called()


if __name__ == '__main__':
	from unittest import main
	main()
