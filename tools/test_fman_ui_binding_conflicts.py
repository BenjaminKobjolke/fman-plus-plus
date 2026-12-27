"""Tests for the isolated shortcut-conflict UI fixture."""

from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory
import zipfile
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src' / 'main' / 'python'))
sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import binding_conflict_fixture
import fman_ui
from launch_cleanup import StaleSweepResult
from parser import parser
from launch_setup import fman_environment


class BindingConflictFixtureTest(TestCase):
	def test_candidate_archive_contains_only_plugin_and_binding_files(self):
		with TemporaryDirectory() as temp:
			result = binding_conflict_fixture.prepare_fixture(
				Path(temp) / 'profile', Path(__file__).resolve().parents[1])
			with zipfile.ZipFile(result.archive_path) as archive:
				self.assertEqual({
					'Space Conflict Fixture/space_conflict_fixture/__init__.py',
					'Space Conflict Fixture/Key Bindings.json',
				}, set(archive.namelist()))
			self.assertFalse(result.candidate_directory.exists())
			self.assertFalse((result.profile / 'Plugins' / 'Third-party' /
				binding_conflict_fixture.CANDIDATE_FOLDER).exists())
			self.assertFalse((result.support_directory /
				'Key Bindings.json').exists())

	def test_missing_candidate_template_fails_clearly(self):
		with TemporaryDirectory() as temp:
			repository_root = Path(temp) / 'repository'
			support_template = (repository_root / 'tools' / 'fman_ui' /
				'binding_conflict_support_plugin' /
				binding_conflict_fixture.SUPPORT_PLUGIN_FOLDER)
			support_template.parent.mkdir(parents=True)
			copytree(
				Path(__file__).resolve().parent / 'fman_ui' /
				'binding_conflict_support_plugin' /
				binding_conflict_fixture.SUPPORT_PLUGIN_FOLDER,
				support_template)
			with self.assertRaisesRegex(FileNotFoundError, 'candidate'):
				binding_conflict_fixture.prepare_fixture(
					Path(temp) / 'profile', repository_root)

	def test_parser_and_default_environment_are_opt_in(self):
		self.assertFalse(parser().parse_args(['launch']).binding_conflict_plugin)
		self.assertTrue(parser().parse_args([
			'launch', '--binding-conflict-plugin']).binding_conflict_plugin)
		with patch.dict('os.environ', {
			'FMAN_UI_BINDING_CONFLICT_PROFILE': 'inherited',
		}, clear=True):
			environment = fman_environment({'profile': 'profile'})
		self.assertNotIn('FMAN_UI_BINDING_CONFLICT_PROFILE', environment)
		with patch.dict('os.environ', {
			'FMAN_UI_BINDING_CONFLICT_PROFILE': 'inherited',
		}, clear=True):
			environment = fman_environment({
				'profile': str(Path('profile').resolve()),
				'binding_conflict_fixture': {'archive_path': 'fixture.zip'},
			})
		self.assertEqual(str(Path('profile').resolve()),
			environment['FMAN_UI_BINDING_CONFLICT_PROFILE'])

	def test_launch_stages_fixture_only_when_requested(self):
		with TemporaryDirectory() as temp, \
			patch.dict('os.environ', {'TEMP': temp}), \
			patch.object(fman_ui, '_start_fman', return_value={}), \
			patch.object(fman_ui, 'reap_stale', return_value=StaleSweepResult()), \
			patch.object(fman_ui, 'detached_popen'), \
			patch.object(fman_ui, 'read_startup_prompts', return_value={},
				create=True):
			plain = fman_ui._launch(parser().parse_args(['launch']))
			opted = fman_ui._launch(parser().parse_args([
				'launch', '--binding-conflict-plugin']))
			self.assertNotIn('binding_conflict_fixture', plain)
			self.assertIn('binding_conflict_fixture', opted)
			metadata = opted['binding_conflict_fixture']
			self.assertTrue(Path(metadata['archive_path']).is_file())
			self.assertTrue(Path(metadata['support_directory']).is_dir())
			self.assertTrue(Path(metadata['binding_file']).is_relative_to(
				Path(opted['profile'])))

