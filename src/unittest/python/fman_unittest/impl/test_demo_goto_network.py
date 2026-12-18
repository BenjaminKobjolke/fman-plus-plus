"""Safety and integration tests for the isolated network Go To demo."""

import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import MagicMock, patch

from fbs_runtime.platform import is_windows
from PyQt5.QtWidgets import QApplication, QWidget

from fman.url import as_url
from core.commands.goto import GoTo
from core.commands.opening import OpenDirectory
from fman.impl.demo_goto_network_fixture import (
	DEMO_ID, activate_network_demo_fixture,
)


# The fixture stands in for SMB shares behind core.fs.local.windows, which
# imports pywin32; the recording demos themselves drive Windows windows.
@skipUnless(is_windows(), 'Windows network shares')
class NetworkDemoFixtureTest(TestCase):
	def setUp(self):
		self.temp = tempfile.TemporaryDirectory()
		self.addCleanup(self.temp.cleanup)
		self.root = Path(self.temp.name).resolve()
		self.profile = self.root / 'fman-demo-profile'
		self.profile.mkdir()

	def test_refuses_wrong_demo_and_profile_outside_temp_directory(self):
		with self.assertRaises(RuntimeError):
			activate_network_demo_fixture(DEMO_ID + 1, self.profile)
		with tempfile.TemporaryDirectory() as profile:
			with self.assertRaises(RuntimeError):
				activate_network_demo_fixture(DEMO_ID, profile)

	def test_refuses_normal_user_profile_even_if_it_is_the_active_profile(self):
		with patch.dict(os.environ, {'APPDATA': str(self.root)}):
			user_profile = self.root / 'fman'
			user_profile.mkdir()
			with self.assertRaises(RuntimeError):
				activate_network_demo_fixture(DEMO_ID, user_profile)

	def test_seeds_only_the_demo_profile_and_restores_patches_and_caches(self):
		from core import network_suggestions

		previous = network_suggestions._LOOKUPS
		fixture = activate_network_demo_fixture(DEMO_ID, self.profile)
		self.addCleanup(fixture.close)
		self.assertIsNot(previous, network_suggestions._LOOKUPS)
		self.assertIn(r'\\fman-demo-online\Projects', fixture.visited_paths)
		self.assertIn(r'\\fman-demo-offline\Archive', fixture.visited_paths)
		visited_file = self.profile / 'Plugins/User/Settings/Visited Paths.json'
		self.assertTrue(visited_file.is_file())
		fixture.close()
		self.assertIs(previous, network_suggestions._LOOKUPS)
		self.assertEqual([], fixture.patches)

	def test_restores_previous_visited_paths_file_on_success(self):
		path = self.profile / 'Plugins/User/Settings/Visited Paths.json'
		path.parent.mkdir(parents=True)
		original = b'{"keep": 7}\n'
		path.write_bytes(original)
		fixture = activate_network_demo_fixture(DEMO_ID, self.profile)
		fixture.close()
		self.assertEqual(original, path.read_bytes())

	def test_restores_all_patches_and_caches_when_activation_setup_fails(self):
		from core import network_suggestions

		previous = network_suggestions._LOOKUPS
		with patch('fman.impl.demo_goto_network_fixture._seed_profile',
				side_effect=OSError('fixture setup failed')):
			with self.assertRaisesRegex(OSError, 'fixture setup failed'):
				activate_network_demo_fixture(DEMO_ID, self.profile)
		self.assertIs(previous, network_suggestions._LOOKUPS)
		self.assertEqual([], list(self.profile.iterdir()))

	def test_observation_captures_only_after_expected_state_and_times_out(self):
		from fman.impl.demo_goto_network import NetworkGoToDemo
		from fman.impl.demo_goto_network_steps import ObserveNetworkDemo
		client = SimpleNamespace(send_screenshot=lambda *a, **k: None)
		screenshots = SimpleNamespace(screenshot_png=lambda: b'png')
		advance, fail = SimpleNamespace(call_count=0), SimpleNamespace(call_count=0)
		advance_fn = lambda: setattr(advance, 'call_count', advance.call_count + 1)
		fail_fn = lambda: setattr(fail, 'call_count', fail.call_count + 1)
		player = NetworkGoToDemo(
			SimpleNamespace(), client, screenshots, advance_fn, fail_fn,
			SimpleNamespace(get_panes=lambda: []))
		step = ObserveNetworkDemo('still', 'path:file:///missing', 0)
		with patch('fman.impl.demo_goto_network.time.monotonic', side_effect=(1, 2)):
			player.run(step)
		self.assertEqual(0, advance.call_count)
		self.assertEqual(1, fail.call_count)

	def test_observation_uploads_only_after_expected_path_is_visible(self):
		from fman.impl.demo_goto_network import NetworkGoToDemo
		from fman.impl.demo_goto_network_steps import ObserveNetworkDemo
		client = SimpleNamespace(send_screenshot=lambda *a, **k: None)
		screenshots = SimpleNamespace(screenshot_png=lambda: b'png')
		pane = SimpleNamespace(get_path=lambda: 'file:///ready')
		advance, fail = SimpleNamespace(call_count=0), SimpleNamespace(call_count=0)
		player = NetworkGoToDemo(
			SimpleNamespace(), client, screenshots,
			lambda: setattr(advance, 'call_count', advance.call_count + 1),
			lambda: setattr(fail, 'call_count', fail.call_count + 1),
			SimpleNamespace(get_panes=lambda: [pane]))
		with patch.object(client, 'send_screenshot') as capture:
			player.run(ObserveNetworkDemo('still', 'path:file:///ready'))
		capture.assert_called_once_with('still', png=b'png')
		self.assertEqual(1, advance.call_count)
		self.assertEqual(0, fail.call_count)

	def test_script_captures_each_expected_still_exactly_once(self):
		from automated_screenshot_connector.steps import CustomStep, flatten
		from fman.impl.demo_goto_network_steps import CAPTURE_NAMES, ObserveNetworkDemo
		from fman.impl.demo_scripts_goto_network import GOTO_NETWORK_CLIP

		# The recorder writes <name>.png, so a repeated name loses the first still.
		captured = [
			action.step.name for _, action in flatten(GOTO_NETWORK_CLIP.steps)
			if isinstance(action, CustomStep)
			and isinstance(action.step, ObserveNetworkDemo)
		]
		self.assertEqual(list(CAPTURE_NAMES), captured)

	def test_real_goto_and_open_directory_navigate_fixture_servers_and_shares(self):
		fixture = activate_network_demo_fixture(DEMO_ID, self.profile)
		self.addCleanup(fixture.close)
		self._install_test_mother_fs()
		pane = _Pane()
		goto = GoTo(pane)

		selected = goto._get_target_location(
			r'\\fman-demo-online', r'\\fman-demo-online')
		self.assertEqual('network://fman-demo-online', selected)
		from fman.fs import exists
		self.assertFalse(exists(as_url(r'\\fman-demo-online')))
		goto._open_or_forget(selected, fixture.visited_paths)
		self.assertEqual('network://fman-demo-online', pane.path)
		self.assertEqual(['Projects', 'Public'], pane.children)

		share = goto._get_target_location(
			r'\\fman-demo-online\Projects',
			r'\\fman-demo-online\Projects')
		self.assertTrue(share.startswith('file://'))
		goto._open_or_forget(share, fixture.visited_paths)
		self.assertEqual(share, pane.path)
		self.assertEqual(['Brief.txt', 'Roadmap.txt'], pane.children)

	def test_both_typed_roots_and_offline_server_use_real_goto_routing(self):
		fixture = activate_network_demo_fixture(DEMO_ID, self.profile)
		self.addCleanup(fixture.close)
		self._install_test_mother_fs()
		pane = _Pane()
		goto = GoTo(pane)
		for typed_root in (r'\\', '//'):
			with self.subTest(typed_root=typed_root):
				target = goto._get_target_location(typed_root, None)
				self.assertEqual('network://', target)
				goto._open_or_forget(target, fixture.visited_paths)
				self.assertEqual(
					['fman-demo-online', 'fman-demo-offline'], pane.children)

		offline_path = r'\\fman-demo-offline\Archive'
		self.assertIn(offline_path, fixture.visited_paths)
		target = goto._get_target_location(r'\\fman-demo-offline',
			r'\\fman-demo-offline')
		with patch('core.commands.opening.show_alert') as alert:
			goto._open_or_forget(target, fixture.visited_paths)
		alert.assert_called_once()
		self.assertIn(offline_path, fixture.visited_paths)

	def test_fixture_keeps_local_folder_navigation_on_original_filesystem(self):
		fixture = activate_network_demo_fixture(DEMO_ID, self.profile)
		self.addCleanup(fixture.close)
		self._install_test_mother_fs()
		local_folder = self.root / 'ordinary-folder'
		local_folder.mkdir()
		(local_folder / 'local.txt').write_text('local', encoding='utf-8')
		pane = _Pane()
		goto = GoTo(pane)
		goto._open_or_forget(as_url(str(local_folder)), fixture.visited_paths)
		self.assertEqual(['local.txt'], pane.children)

	def _install_test_mother_fs(self):
		from core.fs.local import LocalFileSystem, NetworkFileSystem
		from fman.impl.plugins.mother_fs import MotherFileSystem

		mother_fs = MotherFileSystem(icon_provider=None)
		mother_fs.add_child('file://', LocalFileSystem())
		mother_fs.add_child('network://', NetworkFileSystem())
		patcher = patch(
			'fman.impl.application_context.get_application_context',
			return_value=SimpleNamespace(mother_fs=mother_fs),
		)
		patcher.start()
		self.addCleanup(patcher.stop)


class NetworkDemoPlayerTest(TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app = QApplication.instance() or QApplication([])

	def test_network_steps_delegate_and_cleanup_on_abort(self):
		from automated_screenshot_connector import DemoClient
		from automated_screenshot_connector.steps import CustomStep, DemoScript
		from fman.impl.demo import DemoPlayer
		from fman.impl.demo_goto_network_steps import (
			CleanupNetworkDemo, PrepareNetworkDemo,
		)
		window = QWidget()
		self.addCleanup(window.close)
		player = DemoPlayer(
			window, MagicMock(spec=DemoClient),
			DemoScript(id=DEMO_ID, name='test', steps=()), 1, MagicMock(),
			plugin_support=MagicMock(),
		)
		demo = MagicMock()
		player._network_goto_demo = demo
		with patch.object(player, '_advance') as advance:
			player._execute(CustomStep(PrepareNetworkDemo()))
		self.assertEqual(1, demo.run.call_count)
		# NetworkGoToDemo advances the script itself; a second one skips a step.
		advance.assert_not_called()
		with patch('fman.impl.demo.QApplication.instance', return_value=None):
			player._fail()
		demo.stop.assert_called_once_with()
		demo.reset_mock()
		with patch.object(player, '_advance'):
			player._execute(CustomStep(CleanupNetworkDemo()))
		self.assertEqual(1, demo.run.call_count)


class _Pane:
	def __init__(self):
		self.path = None
		self.children = []

	def run_command(self, name, args):
		self.assert_command = name
		OpenDirectory(self)(**args)

	def set_path(self, url, callback=None, onerror=None):
		from fman.fs import iterdir

		self.path = url
		self.children = list(iterdir(url))
		if callback is not None:
			callback()

