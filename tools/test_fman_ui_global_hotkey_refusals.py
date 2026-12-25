"""Tests for sessions and desktops the global hotkey check refuses."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
from global_hotkey_fake_world import (
	FakeWorld, FakeWorldTestCase, SESSION_ID,
)
from global_hotkey_models import (
	FIXTURE_CHORDS, Outcome, ProcessIdentity, Reason, SETTING, inconclusive,
)


class GlobalHotkeyRefusalTest(FakeWorldTestCase):
	def _assert_refused(self, reason):
		"""Refusals happen before fman or the desktop is changed."""
		result = self._assert_stops(Outcome.INCONCLUSIVE, reason)
		self.assertEqual(0, self.world.presses)
		self.assertFalse(
			[path for method, path, _ in self.world.requests if method == 'POST'])
		self.assertIsNone(result.cleanup)
		return result

	def test_refuses_when_every_fixture_chord_is_taken(self):
		self.world.taken_chords = {chord.name for chord in FIXTURE_CHORDS}
		self._assert_refused(Reason.NO_FREE_CHORD)

	def test_refuses_unsafe_sessions(self):
		outside = self.root / 'outside'
		outside.mkdir()
		for change in ({'profile': str(outside)}, {'left': str(outside)},
				{'demo': 25}):
			with self.subTest(change=change):
				original = dict(self.world.session)
				self.world.session.update(change)
				self._assert_refused(Reason.UNSAFE_SESSION)
				self.world.session = original

	def test_refuses_a_linked_fixture_folder(self):
		outside = self.root / 'outside'
		outside.mkdir()
		link = self.root / SESSION_ID / 'link'
		try:
			link.symlink_to(outside, target_is_directory=True)
		except OSError as error:
			self.skipTest('Links are unavailable: %s' % error)
		self.world.session['left'] = str(link)
		self._assert_refused(Reason.UNSAFE_SESSION)

	def test_refuses_a_pane_outside_the_fixtures(self):
		api = self.world.api
		def outside(session, method, path, payload=None, *, timeout):
			if path == '/v1/state':
				return {'panes': [{'path': 'file://C:/Windows'}]}
			return api(session, method, path, payload, timeout=timeout)
		self.world.api = outside
		self._assert_refused(Reason.UNSAFE_SESSION)

	def test_refuses_unowned_processes_and_windows(self):
		for change in (
				lambda: setattr(self.world, 'running', None),
				lambda: setattr(self.world, 'running', ProcessIdentity(11, 9.0)),
				lambda: setattr(self.world, 'window_pid', 77),
				lambda: self.world.session.update(window={}),
				lambda: self.world.session.pop('fman_pid')):
			with TemporaryDirectory() as temporary:
				self.world = FakeWorld(Path(temporary).resolve())
				change()
				self._assert_refused(Reason.OWNERSHIP_LOST)

	def test_refuses_an_unsafe_desktop(self):
		self.world.desktop_available = False
		self._assert_refused(Reason.DESKTOP_UNAVAILABLE)
		self.world.desktop_available = True
		self.world.key_held = True
		self._assert_refused(Reason.KEYS_HELD)

	def test_refuses_an_existing_shortcut_and_keeps_it(self):
		self.world.write_settings({SETTING: 'Ctrl+Alt+F'})
		self._assert_refused(Reason.SHORTCUT_ALREADY_SET)
		self.assertEqual({SETTING: 'Ctrl+Alt+F'}, self.world.read_settings())

	def test_refuses_while_a_dialog_is_open(self):
		self.world.dialog = {'type': 'MessageBox'}
		self._assert_refused(Reason.DIALOG_OPEN)
		self.assertIsNotNone(self.world.dialog)

	def test_refuses_while_another_check_runs(self):
		stop = inconclusive(Reason.CHECK_RUNNING)
		with patch.object(FakeWorld, '__enter__', side_effect=stop):
			self._assert_refused(Reason.CHECK_RUNNING)


if __name__ == '__main__':
	main()
