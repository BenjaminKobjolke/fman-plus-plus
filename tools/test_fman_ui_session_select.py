"""Tests for choosing which fman UI session a driver command talks to."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest import main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from parser import parser
import session_select

OWN_ID = 'a' * 32
OTHER_ID = 'b' * 32


class SessionSelectTest(TestCase):
	def setUp(self):
		temp = TemporaryDirectory()
		self.addCleanup(temp.cleanup)
		self.root = Path(temp.name)
		self.current = self.root / session_select.CURRENT_FILE

	def _session(self, session_id):
		session = {'session_id': session_id, 'port': 1}
		session_root = self.root / session_id
		session_root.mkdir()
		(session_root / session_select.SESSION_FILE).write_text(
			json.dumps(session), encoding='utf-8')
		return session

	def _select(self, session_id, stale=()):
		with patch.object(session_select, 'is_stale',
				side_effect=lambda root, _now: Path(root).name in stale):
			return session_select.select_session(self.root, session_id, 0.0)

	def test_explicit_id_wins_over_current(self):
		own = self._session(OWN_ID)
		self.current.write_text(json.dumps(self._session(OTHER_ID)))
		self.assertEqual(own, self._select(OWN_ID))

	def test_malformed_id_is_refused(self):
		with self.assertRaisesRegex(RuntimeError, 'Invalid session id'):
			self._select('..\\x')

	def test_unknown_id_is_closed_or_reaped(self):
		with self.assertRaisesRegex(RuntimeError, 'closed or reaped'):
			self._select(OWN_ID)

	def test_without_id_the_only_live_session_is_used(self):
		own = self._session(OWN_ID)
		self.current.write_text(json.dumps(own))
		self.assertEqual(own, self._select(None))

	def test_without_id_a_second_live_session_is_refused(self):
		self.current.write_text(json.dumps(self._session(OWN_ID)))
		self._session(OTHER_ID)
		with self.assertRaises(RuntimeError) as raised:
			self._select(None)
		message = str(raised.exception)
		self.assertIn(OWN_ID, message)
		self.assertIn(OTHER_ID, message)
		self.assertIn('--session', message)

	def test_without_id_a_stale_other_session_is_ignored(self):
		own = self._session(OWN_ID)
		self.current.write_text(json.dumps(own))
		self._session(OTHER_ID)
		self.assertEqual(own, self._select(None, stale={OTHER_ID}))

	def test_refresh_current_leaves_another_sessions_pointer(self):
		other = json.dumps({'session_id': OTHER_ID})
		self.current.write_text(other)
		session_select.refresh_current(
			self.current, {'session_id': OWN_ID, 'port': 2})
		self.assertEqual(other, self.current.read_text())

	def test_refresh_current_rewrites_its_own_pointer(self):
		self.current.write_text(json.dumps({'session_id': OWN_ID}))
		session = {'session_id': OWN_ID, 'port': 2}
		session_select.refresh_current(self.current, session)
		self.assertEqual(session, json.loads(self.current.read_text()))

	def test_refresh_current_does_not_create_a_missing_pointer(self):
		session_select.refresh_current(self.current, {'session_id': OWN_ID})
		self.assertFalse(self.current.exists())

	def test_parser_accepts_session_except_on_launch(self):
		keys = parser().parse_args(['keys', 'Down', '--session', OWN_ID])
		state = parser().parse_args(['state', '--session', OWN_ID])
		self.assertEqual((OWN_ID, OWN_ID), (keys.session, state.session))
		with patch('sys.stderr'), self.assertRaises(SystemExit):
			parser().parse_args(['launch', '--session', OWN_ID])


if __name__ == '__main__':
	main()
