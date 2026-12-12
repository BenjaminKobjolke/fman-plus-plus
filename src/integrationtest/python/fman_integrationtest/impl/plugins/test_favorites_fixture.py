"""Integration coverage for the disposable FMAN-Favorites driver plugin."""

from pathlib import Path
from shutil import copytree, rmtree
from tempfile import mkdtemp

from fman_integrationtest.plugin_tests import PluginTest


class FavoritesFixturePluginTest(PluginTest):
	def setUp(self):
		super().setUp()
		fixture_root = mkdtemp()
		self.addCleanup(rmtree, fixture_root)
		repo_root = Path(__file__).resolve().parents[6]
		source = repo_root / 'tools' / 'fman_ui' / 'favorites_test_plugin' / \
			'FMAN-Favorites'
		self._fixture_dir = str(Path(fixture_root) / 'FMAN-Favorites')
		copytree(source, self._fixture_dir)
		self.assertTrue(self._plugin_support.load_plugin(self._fixture_dir))
		self.addCleanup(self._plugin_support.unload_plugin, self._fixture_dir)

	def test_fixture_registers_pane_command_with_owning_directory(self):
		self.assertIn('go_to_favorite', self._panecmd_registry.get_commands())
		self.assertEqual(self._fixture_dir,
			self._plugin_support.get_command_plugin_dir('go_to_favorite'))
