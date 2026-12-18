"""Focused tests for fixture readiness polling."""

import unittest
from unittest.mock import Mock

from startup_fixtures import wait_for_fixtures


def _state(left, right):
	return {'panes': [{'path': left}, {'path': right}]}


class StartupFixturesTest(unittest.TestCase):
	def setUp(self):
		self.session = {'left': r'C:\test left', 'right': r'D:\test right'}
		self.prompts = {'dialog': None}

	def _wait(self, state, api, clock, prompts=None, session=None, open_folders=True):
		return wait_for_fixtures(session or self.session, state,
			self.prompts if prompts is None else prompts, api, open_folders,
			clock=clock, sleep=Mock(), timeout=10)

	def test_waits_until_requested_paths_are_open(self):
		api = Mock(side_effect=[
			_state('null://', 'null://'),
			_state('file:///C:/test%20left', r'D:\test right'),
		])
		state = self._wait({'panes': []}, api, Mock(return_value=0))
		self.assertEqual('file:///C:/test%20left', state['panes'][0]['path'])
		self.assertIs(self.prompts, state['startup_prompts'])

	def test_matches_unc_file_url_and_raw_unc_path(self):
		session = {'left': r'\\server\share', 'right': r'\\server\share\sub'}
		state = self._wait(
			_state('file://server/share', '\\\\SERVER\\share\\sub\\'), Mock(),
			Mock(return_value=0), session=session)
		self.assertEqual('file://server/share', state['panes'][0]['path'])

	def test_matches_native_drive_urls_without_decoding_literal_characters(self):
		cases = (
			(r'C:\test left', 'file://C:/TEST LEFT/', r'D:\test right',
			 'file://D:/test right/'),
			(r'C:\literal%20 # ü', 'file://C:/literal%20 # Ü',
			 r'D:\other%name', 'file://D:/other%name'),
		)
		for left, left_url, right, right_url in cases:
			with self.subTest(left=left):
				session = {'left': left, 'right': right}
				state = self._wait(_state(left_url, right_url), Mock(),
					Mock(return_value=0), session=session)
				self.assertIs(self.prompts, state['startup_prompts'])

	def test_native_percent_escape_does_not_match_decoded_folder(self):
		session = {'left': r'C:\test left', 'right': r'D:\test right'}
		with self.assertRaisesRegex(RuntimeError, 'last paths'):
			self._wait(_state('file://C:/test%20left', r'D:\test right'),
				Mock(return_value=_state('file://C:/test%20left', r'D:\test right')),
				Mock(side_effect=[0, 0, 11]), session=session)

	def test_matches_native_unc_url_and_rejects_other_roots(self):
		session = {'left': r'\\server\share\folder', 'right': r'\\host\share\folder'}
		state = self._wait(
			_state('file:////SERVER/share/folder/', 'file:////host/share/folder'),
			Mock(), Mock(return_value=0), session=session)
		self.assertIs(self.prompts, state['startup_prompts'])
		for actual in ('file://D:/test left', 'file://C:/elsewhere',
				'file:////other/share/folder'):
			with self.subTest(actual=actual):
				with self.assertRaisesRegex(RuntimeError, 'last paths'):
					self._wait(_state(actual, r'D:\test right'),
						Mock(return_value=_state(actual, r'D:\test right')),
						Mock(side_effect=[0, 0, 11]))

	def test_non_ascii_drive_lookalike_is_not_a_native_drive_url(self):
		# 'ſ'.upper() == 'S' and 'ſ'.casefold() == 's'.
		session = {'left': r'S:\folder', 'right': r'D:\test right'}
		actual = 'file://ſ:/folder'
		with self.assertRaisesRegex(RuntimeError, 'last paths'):
			self._wait(_state(actual, r'D:\test right'),
				Mock(return_value=_state(actual, r'D:\test right')),
				Mock(side_effect=[0, 0, 11]), session=session)

	def test_unc_url_does_not_match_drive_relative_path(self):
		session = {'left': r'\share', 'right': r'D:\test right'}
		with self.assertRaisesRegex(RuntimeError, 'last paths'):
			self._wait(_state('file://server/share', r'D:\test right'),
				Mock(return_value=_state('file://server/share', r'D:\test right')),
				Mock(side_effect=[0, 0, 11]), session=session)

	def test_reports_final_paths_and_dialog_after_timeout(self):
		api = Mock(return_value=_state('file:///C:/elsewhere', None))
		with self.assertRaises(RuntimeError) as raised:
			self._wait(_state('null://', 'null://'), api,
				Mock(side_effect=[0, 0, 11]), prompts={'dialog': 'Update available'})
		message = str(raised.exception)
		self.assertIn('file:///C:/elsewhere', message)
		self.assertIn('Update available', message)

	def test_fails_fast_on_plugin_load_error_in_any_case(self):
		api = Mock()
		with self.assertRaisesRegex(RuntimeError, 'PYTE'):
			self._wait({'panes': []}, api, Mock(return_value=0),
				prompts={'dialog': "Plugin 'Core' FAILED TO LOAD: PYTE"})
		api.assert_not_called()

	def test_skips_readiness_for_first_start_demo_and_restored_panes(self):
		for session, open_folders in (
				(dict(self.session, first_start=True), True),
				(dict(self.session, demo=60), True),
				(self.session, False)):
			api = Mock()
			state = self._wait({'panes': []}, api, Mock(return_value=0),
				session=session, open_folders=open_folders)
			api.assert_not_called()
			self.assertIs(self.prompts, state['startup_prompts'])

	def test_wraps_api_failure(self):
		api = Mock(side_effect=OSError('refused'))
		with self.assertRaisesRegex(RuntimeError, 'startup API failed: refused'):
			self._wait({'panes': []}, api, Mock(return_value=0))


if __name__ == '__main__':
	unittest.main()
