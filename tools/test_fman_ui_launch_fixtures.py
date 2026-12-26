"""Tests for the fixtures that fman UI driver launches create on request."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import ANY, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from fixtures import FAVORITES_PLUGIN_PACKAGE
from launch_case import LaunchCase
from test_fman_ui_cleanup_stages import without_real_recycle_bin


class LaunchFixturesTest(LaunchCase):
	def test_launch_creates_archive_fixture_and_reports_its_path(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp, archive=3)
			archive = Path(session['left']) / 'archive.zip'
			self.assertEqual(str(archive), session['archive'])
			self.assertTrue(archive.is_file())

	def test_launch_forwards_large_file_option_to_archive_fixture(self):
		with TemporaryDirectory() as temp, \
			patch.object(
				fman_ui, 'make_archive_fixture', return_value=Path('archive.zip')
			) as make_archive:
			session = self._launch(temp, archive=3, archive_large_file=True)
		make_archive.assert_called_once_with(
			Path(session['left']), 3, include_large_file=True)

	def test_launch_with_caller_left_does_not_create_archive_fixture(self):
		with TemporaryDirectory() as temp:
			left = Path(temp) / 'provided-left'
			left.mkdir()
			session = self._launch(temp, archive=3, left=str(left))
			self.assertNotIn('archive', session)
			self.assertFalse((left / 'archive.zip').exists())

	def test_launch_installs_platform_test_plugin_only_when_requested(self):
		with TemporaryDirectory() as temp, \
			patch('launch_extras.install_platform_test_plugin') as install:
			session = self._launch(temp, platform_test_plugin=True)
			install.assert_called_once_with(
				Path(session['profile']),
				Path(fman_ui.__file__).resolve().parents[2],
			)
			self.assertTrue(session['platform_test_plugin'])

		with TemporaryDirectory() as temp, \
			patch('launch_extras.install_platform_test_plugin') as install:
			session = self._launch(temp)
			install.assert_not_called()
			self.assertNotIn('platform_test_plugin', session)

	def test_launch_saves_favorites_fixture_directory_before_startup(self):
		with TemporaryDirectory() as temp:
			def start_fman(session, _session_root):
				plugin_dir = Path(session['favorites_plugin_dir'])
				self.assertTrue((plugin_dir / FAVORITES_PLUGIN_PACKAGE /
					'__init__.py').is_file())
				self.assertEqual(str(plugin_dir), session['favorites_plugin_dir'])
			with patch.object(fman_ui, '_start_fman', side_effect=start_fman):
				session = self._launch(temp, favorites_plugin=True)
			stored = json.loads((Path(session['profile']).parent /
				'session.json').read_text(encoding='utf-8'))
			self.assertEqual(session['favorites_plugin_dir'],
				stored['favorites_plugin_dir'])
			self.assertEqual('FMAN-Favorites',
				Path(session['favorites_plugin_dir']).name)

	def test_launch_does_not_install_favorites_fixture_by_default(self):
		with TemporaryDirectory() as temp, \
			patch('launch_extras.install_favorites_plugin') as install:
			session = self._launch(temp)
		install.assert_not_called()
		self.assertNotIn('favorites_plugin_dir', session)

	def test_favorites_fixture_uses_a_separate_directory_per_session(self):
		with TemporaryDirectory() as temp:
			first = self._launch(temp, favorites_plugin=True)
			second = self._launch(temp, favorites_plugin=True)
			self.assertNotEqual(first['favorites_plugin_dir'],
				second['favorites_plugin_dir'])
			self.assertTrue(Path(first['favorites_plugin_dir']).is_dir())
			self.assertTrue(Path(second['favorites_plugin_dir']).is_dir())

	def test_failed_favorites_plugin_startup_removes_session_fixture(self):
		with TemporaryDirectory() as temp:
			unrelated = Path(temp) / 'unrelated-profile'
			unrelated.mkdir()
			sentinel = unrelated / 'keep.txt'
			sentinel.write_text('keep', encoding='utf-8')
			template = (Path(fman_ui.__file__).resolve().parents[2] /
				'tools' / 'fman_ui' / 'favorites_test_plugin' /
				'FMAN-Favorites')
			def fail_start(session, _session_root):
				self.assertTrue(Path(session['favorites_plugin_dir']).is_dir())
				raise RuntimeError('startup failed')
			with patch.object(fman_ui, '_start_fman', side_effect=fail_start):
				with self.assertRaisesRegex(RuntimeError, 'startup failed'):
					self._launch(temp, favorites_plugin=True)
			self.assertEqual([], list((Path(temp) / 'fman-ui').glob('*/')))
			self.assertEqual('keep', sentinel.read_text(encoding='utf-8'))
			self.assertTrue((template / 'README.md').is_file())

	def test_close_removes_favorites_fixture_but_leaves_unrelated_files(self):
		with TemporaryDirectory() as temp:
			unrelated = Path(temp) / 'unrelated.txt'
			unrelated.write_text('keep', encoding='utf-8')
			session = self._launch(temp, favorites_plugin=True)
			plugin_dir = Path(session['favorites_plugin_dir'])
			self.assertTrue(plugin_dir.is_dir())
			with patch.object(fman_ui, '_root', return_value=Path(temp) / 'fman-ui'), \
				patch.object(fman_ui, '_clear_current'), \
				without_real_recycle_bin():
				fman_ui._run(SimpleNamespace(action='close'))
			self.assertFalse(plugin_dir.exists())
			self.assertEqual('keep', unrelated.read_text(encoding='utf-8'))

	def test_launch_creates_large_left_fixture_and_core_settings(self):
		with TemporaryDirectory() as temp:
			session = self._launch(
				temp, large=3, core_settings='{"file_age_style": "tint"}')
			self.assertIn(
				call(session, 'POST', '/v1/window', {'width': 1280, 'height': 800}),
				self.api_calls)
			self.assertEqual(1, len(self.api_calls))
			self.assertEqual(3, len(list((Path(session['left']) / 'large').iterdir())))
			self.assertFalse((Path(session['right']) / 'large').exists())
			settings_path = (Path(session['profile']) / 'Plugins' / 'User' /
				'Settings' / 'Core Settings.json')
			self.assertEqual({'file_age_style': 'tint'},
				json.loads(settings_path.read_text(encoding='utf-8')))

	def test_launch_creates_text_only_in_generated_left_fixture(self):
		with TemporaryDirectory() as temp:
			provided_right = Path(temp) / 'provided-right'
			provided_right.mkdir()
			sentinel = provided_right / 'keep.txt'
			sentinel.write_text('keep', encoding='utf-8')
			session = self._launch(temp, large=2, large_text=True,
				right=str(provided_right))
			files = sorted((Path(session['left']) / 'large').iterdir())
			self.assertIn('needle', files[0].read_text(encoding='utf-8'))
			self.assertNotIn('needle', files[1].read_text(encoding='utf-8'))
			self.assertEqual('keep', sentinel.read_text(encoding='utf-8'))
			self.assertFalse((provided_right / 'large').exists())

	def test_high_count_text_option_is_forwarded_to_generator(self):
		with TemporaryDirectory() as temp, \
			patch.object(fman_ui, 'make_large_folder') as make_large:
			self._launch(temp, large=250000, large_text=True)
		make_large.assert_called_once_with(ANY, 250000, ANY, text=True)

	def test_launch_creates_deep_left_fixture_and_reports_level_six(self):
		with TemporaryDirectory() as temp:
			session = self._launch(temp, deep=2)
			deep = Path(session['left']) / 'deep' / 'level_1' / 'level_2' / \
				'level_3' / 'level_4' / 'level_5' / 'level_6'
			self.assertEqual(str(deep), session['deep'])
			self.assertTrue(deep.is_dir())

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_launch_creates_and_reports_network_share_when_requested(self):
		with TemporaryDirectory() as temp, \
			patch('network_share.Path.is_dir', return_value=True):
			session = self._launch(temp, network_share=True)
			self.assertTrue(session['network_share'].startswith(
				'network://localhost/D$/'))
			self.assertTrue(session['network_share'].endswith('/share'))
			self.assertTrue(session['network_share_unc'].endswith('\\share'))
			self.assertTrue((Path(session['profile']).parent / 'share' /
				'visible.txt').is_file())

	@skipUnless(os.name == 'nt', 'Windows-only fixture')
	def test_launch_creates_shortcut_fixtures_before_fman_starts(self):
		order = []
		fixtures = SimpleNamespace(to_dict=lambda: {
			'local': 'l.lnk', 'offline': 'o.lnk', 'offline_target': r'\\x\y',
		})
		def make(left):
			order.append(('shortcuts', left))
			return fixtures
		with TemporaryDirectory() as temp, \
			patch.object(os, 'name', 'nt'), \
			patch('launch_extras.make_shortcut_fixtures', side_effect=make), \
			patch.object(fman_ui, '_start_fman',
				side_effect=lambda *_args: order.append(('start', None))):
			session = self._launch(temp, shortcuts=True)
		self.assertEqual(
			[('shortcuts', Path(session['left'])), ('start', None)], order)
		self.assertEqual(fixtures.to_dict(), session['shortcuts'])

	def test_launch_rejects_shortcuts_outside_windows(self):
		with TemporaryDirectory() as temp, patch.dict(os.environ, {'TEMP': temp}):
			# Restore os.name before Path() runs again: it picks the class from it.
			with patch.object(os, 'name', 'posix'), \
				self.assertRaisesRegex(ValueError, 'Windows only'):
				fman_ui._launch(SimpleNamespace(left=None, right=None, large=0,
					deep=0, archive=0, core_settings=None, shortcuts=True))
			self.assertFalse((Path(temp) / 'fman-ui').exists())
