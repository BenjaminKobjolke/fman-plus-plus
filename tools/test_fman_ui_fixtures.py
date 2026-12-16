"""Tests for the isolated fman UI driver's fixture setup."""

import importlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fixtures
import plugin_info_catalog

if 'fman' not in sys.modules:
	fman_module = ModuleType('fman')
	fman_module.FMAN_VERSION = 'test'
	fman_module.PLATFORM = 'Windows'
	sys.modules['fman'] = fman_module

core_path = (
	Path(__file__).resolve().parents[1] / 'src' / 'main' / 'resources' /
	'base' / 'Plugins' / 'Core')
sys.path.insert(0, str(core_path))
if 'core' not in sys.modules:
	core_package = ModuleType('core')
	core_package.__path__ = [str(core_path / 'core')]
	sys.modules['core'] = core_package
FmanApiClient = importlib.import_module('core.fman_api').FmanApiClient


class FixturesTest(TestCase):
	def test_plugin_info_catalog_has_short_and_long_readme_descriptions(self):
		entries = plugin_info_catalog.plugin_info_catalog()
		self.assertEqual(
			{'FmanShortReadmeFixture', 'FmanLongReadmeFixture'},
			{entry['name'] for entry in entries})
		by_name = {entry['name']: entry['description'] for entry in entries}
		self.assertIn('# Short description', by_name['FmanShortReadmeFixture'])
		self.assertLess(len(by_name['FmanShortReadmeFixture']), 300)
		self.assertIn('# Long description', by_name['FmanLongReadmeFixture'])
		self.assertGreater(len(by_name['FmanLongReadmeFixture']), 4000)

	def test_plugin_info_catalog_is_used_without_api_or_package_downloads(self):
		client = object.__new__(FmanApiClient)
		client._session = Mock()
		with patch.dict(os.environ, {
			'FMAN_UI_PLUGIN_INFO_FIXTURES': '1',
			'FMAN_UI_PLUGIN_INFO_CATALOG': json.dumps(
				plugin_info_catalog.plugin_info_catalog())
		}):
			entries = client.search_catalog('Fman', limit=20)
		self.assertEqual(2, len(entries))
		self.assertTrue(all(entry.description for entry in entries))
		client._session.get.assert_not_called()

	def test_plugin_info_catalog_requires_explicit_fixture_mode(self):
		client = object.__new__(FmanApiClient)
		client._session = Mock()
		response = Mock(status_code=200)
		response.json.return_value = {'plugins': []}
		client._request = Mock(return_value=response)
		with patch.dict(os.environ, {
			'FMAN_UI_PLUGIN_INFO_CATALOG': json.dumps(
				plugin_info_catalog.plugin_info_catalog())
		}, clear=True):
			client.search_catalog('Fman', limit=20)
		client._request.assert_called_once()

	def test_make_virtual_phone_fixture_creates_sample_storage(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			storage = fixtures.make_virtual_phone_fixture(root)
			sample = storage / fixtures.VIRTUAL_PHONE_SAMPLE_PATH
			self.assertEqual(root / fixtures.VIRTUAL_PHONE_FOLDER, storage)
			self.assertTrue((sample.parent).is_dir())
			self.assertEqual(fixtures.VIRTUAL_PHONE_SAMPLE_CONTENT,
				sample.read_text(encoding='utf-8'))

	def test_make_fixture_creates_layout_and_controlled_age_files(self):
		now = 1_800_000_000
		with TemporaryDirectory() as temp, \
			patch.object(fixtures, '_hide') as hide:
			root = Path(temp) / 'fixture'
			fixtures.make_fixture(root, now)
			self.assertTrue((root / 'visible.txt').exists())
			self.assertTrue((root / 'hidden.txt').exists())
			self.assertTrue((root / 'folder').is_dir())
			self.assertTrue((root / '[--brackets--]' / 'visible.txt').exists())
			self.assertEqual(
				{item[0] for item in fixtures.AGE_FIXTURE_DAYS},
				{path.name for path in (root / fixtures.AGE_FOLDER).iterdir()},
			)
			for name, days, _ in fixtures.AGE_FIXTURE_DAYS:
				with self.subTest(name=name):
					self.assertAlmostEqual(
						now - days * fixtures.DAY_SECONDS,
						(root / fixtures.AGE_FOLDER / name).stat().st_mtime,
						delta=1,
					)
			hide.assert_any_call(root / 'hidden.txt')
			hide.assert_any_call(root / fixtures.AGE_FOLDER / 'age_10d_hidden.txt')

	def test_copy_video_fixture_copies_the_source(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			source = root / 'source.mp4'
			source.write_bytes(b'video fixture')
			destination = root / 'left'
			destination.mkdir()
			with patch.object(fixtures, 'VIDEO_SOURCE', Path('source.mp4')):
				fixtures.copy_video_fixture(destination, root)
			video = destination / fixtures.VIDEO_FIXTURE_NAME
			self.assertEqual(source.stat().st_size, video.stat().st_size)
			self.assertEqual(source.read_bytes(), video.read_bytes())

	def test_copy_video_fixture_reports_a_missing_source(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			source = root / 'missing.mp4'
			with patch.object(fixtures, 'VIDEO_SOURCE', Path('missing.mp4')):
				with self.assertRaises(FileNotFoundError) as error:
					fixtures.copy_video_fixture(root / 'left', root)
			self.assertIn(str(source), str(error.exception))

	def test_make_drop_source_creates_disposable_file(self):
		with TemporaryDirectory() as temp:
			path = fixtures.make_drop_source(Path(temp) / 'session')
			self.assertEqual(
				Path(temp) / 'session' / 'drop_source' / 'dropped.txt', path)
			self.assertEqual('drop fixture\n', path.read_text(encoding='utf-8'))

	def test_make_mapped_drive_fixture_writes_known_content(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			fixture = fixtures.make_mapped_drive_fixture(root)
			self.assertEqual(root / fixtures.MAPPED_DRIVE_FOLDER, fixture.parent)
			self.assertEqual(fixtures.MAPPED_DRIVE_CONTENT,
				fixture.read_text(encoding='utf-8'))

	def test_install_drop_plugin_copies_package_to_user_plugins(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			profile = root / 'profile'
			repo = root / 'repo'
			template = (
				repo / 'tools' / 'fman_ui' / 'drop_test_plugin'
				/ 'Drop Test Plugin' / 'drop_test_plugin'
			)
			template.mkdir(parents=True)
			(template / '__init__.py').write_text('template', encoding='utf-8')
			installed = fixtures.install_drop_plugin(profile, repo)
			self.assertEqual('template',
				(installed / '__init__.py').read_text(encoding='utf-8'))

	def test_install_platform_test_plugin_copies_package_to_user_plugins(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			profile = root / 'profile'
			repo = root / 'repo'
			template = (
				repo / 'tools' / 'fman_ui' / 'platform_test_plugin'
				/ 'Platform Test Plugin'
			)
			package = template / 'platform_test_plugin'
			package.mkdir(parents=True)
			(package / '__init__.py').write_text('template', encoding='utf-8')
			installed = fixtures.install_platform_test_plugin(profile, repo)
			self.assertTrue(
				(installed / 'platform_test_plugin' / '__init__.py').is_file())
			self.assertFalse((installed / '__init__.py').exists())
			self.assertEqual('template',
				(installed / 'platform_test_plugin' / '__init__.py').read_text(
					encoding='utf-8'))

	def test_install_favorites_plugin_copies_committed_fixture(self):
		with TemporaryDirectory() as temp:
			repo = Path(__file__).resolve().parents[1]
			source = repo / fixtures.FAVORITES_PLUGIN_TEMPLATE
			source_files = {
				path.relative_to(source): path.read_bytes()
				for path in source.rglob('*') if path.is_file()
			}
			profile = Path(temp) / 'profile'
			installed = fixtures.install_favorites_plugin(profile, repo)
			self.assertEqual(profile / 'Plugins' / 'User' /
				fixtures.FAVORITES_PLUGIN_FOLDER,
				installed)
			self.assertIn(Path('README.md'), source_files)
			self.assertIn(Path(fixtures.FAVORITES_PLUGIN_PACKAGE) / '__init__.py',
				source_files)
			self.assertEqual(source_files, {
				path.relative_to(installed): path.read_bytes()
				for path in installed.rglob('*') if path.is_file()
			})
			self.assertEqual(source_files, {
				path.relative_to(source): path.read_bytes()
				for path in source.rglob('*') if path.is_file()
			})

	def test_install_favorites_plugin_reports_missing_template(self):
		with TemporaryDirectory() as temp:
			with self.assertRaisesRegex(
				FileNotFoundError, 'Favorites test plugin template does not exist'):
				fixtures.install_favorites_plugin(
					Path(temp) / 'profile', Path(temp) / 'repo')

	def test_hide_sets_windows_hidden_attribute(self):
		with TemporaryDirectory() as temp:
			path = Path(temp) / 'hidden.txt'
			path.touch()
			with patch.object(fixtures.os, 'name', 'nt'), \
				patch.object(fixtures.subprocess, 'run') as run:
				fixtures._hide(path)
		run.assert_called_once_with(
			['attrib', '+h', str(path)], check=True,
			stdout=fixtures.subprocess.DEVNULL,
			stderr=fixtures.subprocess.DEVNULL,
		)

	def test_parse_core_settings_accepts_only_json_objects(self):
		self.assertIsNone(fixtures.parse_core_settings(None))
		self.assertEqual({'file_age_style': 'tint'},
			fixtures.parse_core_settings('{"file_age_style":"tint"}'))
		for text in ('[1]', 'null', '"text"'):
			with self.subTest(text=text), self.assertRaisesRegex(
				ValueError, '--core-settings must be a JSON object.'):
				fixtures.parse_core_settings(text)

	def test_write_core_settings_writes_parsed_object_or_nothing(self):
		with TemporaryDirectory() as temp:
			profile = Path(temp) / 'profile'
			fixtures.write_core_settings(profile, None)
			settings_path = profile.joinpath(*fixtures.CORE_SETTINGS_PATH)
			self.assertFalse(settings_path.exists())
			fixtures.write_core_settings(
				profile, fixtures.parse_core_settings('{"file_age_scale":"steps"}'))
			self.assertEqual({'file_age_scale': 'steps'},
				json.loads(settings_path.read_text(encoding='utf-8')))


if __name__ == '__main__':
	from unittest import main
	main()
