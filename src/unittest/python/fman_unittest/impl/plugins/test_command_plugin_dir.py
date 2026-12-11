from unittest import TestCase
from unittest.mock import Mock

from fman.impl.plugins import PluginSupport
from fman.impl.plugins.plugin import Plugin


class PluginCommandNamesTest(TestCase):
	def setUp(self):
		super().setUp()
		self.plugin = Plugin(
			None, Mock(), Mock(), Mock(), Mock(), Mock(), Mock()
		)

	def test_registering_and_unregistering_application_command_tracks_name(self):
		class Copy:
			pass

		self.plugin._register_application_command(Copy)
		self.assertIn('copy', self.plugin.application_command_names)

		self.plugin._unregister_application_command(Copy)
		self.assertNotIn('copy', self.plugin.application_command_names)

	def test_registering_and_unregistering_pane_command_tracks_name(self):
		class OpenTerminal:
			pass

		self.plugin._register_directory_pane_command(OpenTerminal)
		self.assertIn('open_terminal', self.plugin.pane_command_names)

		self.plugin._unregister_directory_pane_command(OpenTerminal)
		self.assertNotIn('open_terminal', self.plugin.pane_command_names)


class PluginSupportCommandPluginDirTest(TestCase):
	def test_returns_directory_that_registered_command(self):
		plugin = _plugin(pane={'copy'})
		plugin_support = self._plugin_support({'C:/Plugins/Copy': plugin})

		self.assertEqual(
			'C:/Plugins/Copy', plugin_support.get_command_plugin_dir('copy')
		)

	def test_last_loaded_plugin_wins_for_duplicate_command(self):
		first = _plugin(pane={'copy'})
		second = _plugin(pane={'copy'})
		plugin_support = self._plugin_support({
			'C:/Plugins/First': first,
			'C:/Plugins/Second': second,
		})

		self.assertEqual(
			'C:/Plugins/Second', plugin_support.get_command_plugin_dir('copy')
		)

	def test_unknown_command_has_no_plugin_directory(self):
		plugin_support = self._plugin_support({
			'C:/Plugins/Copy': _plugin(pane={'copy'})
		})

		self.assertIsNone(plugin_support.get_command_plugin_dir('delete'))

	def test_pane_and_application_command_with_same_name_keep_own_plugin(self):
		plugin_support = self._plugin_support({
			'C:/Plugins/Pane': _plugin(pane={'copy'}),
			'C:/Plugins/App': _plugin(application={'copy'}),
		})

		self.assertEqual(
			'C:/Plugins/Pane', plugin_support.get_command_plugin_dir('copy')
		)
		self.assertEqual(
			'C:/Plugins/App',
			plugin_support.get_command_plugin_dir('copy', True)
		)

	@staticmethod
	def _plugin_support(external_plugins):
		plugin_support = PluginSupport(None, None, None, None, None)
		plugin_support._external_plugins = external_plugins
		return plugin_support


def _plugin(pane=(), application=()):
	return Mock(
		spec=Plugin, pane_command_names=set(pane),
		application_command_names=set(application)
	)
