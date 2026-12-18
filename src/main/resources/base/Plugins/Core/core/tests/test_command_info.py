from core.command_info import info_label, show_command_info
from core.key_bindings import format_shortcut_hint
from fman import OK, YES
from fman.url import as_url
from os.path import dirname, join
from unittest import TestCase
from unittest.mock import Mock, patch

import core.command_info


class CommandInfoLabelTest(TestCase):
	def test_builtin_label_when_command_has_no_plugin_directory(self):
		with patch('core.command_info.get_command_plugin_dir', return_value=None):
			self.assertEqual('Info: Built-in command', info_label('copy', False))

	def test_shipped_plugin_has_builtin_label(self):
		plugin_dir = join(core.command_info._SHIPPED_PLUGINS_DIR, 'Robocopy')
		with patch(
			'core.command_info.get_command_plugin_dir', return_value=plugin_dir
		):
			self.assertEqual('Info: Built-in command', info_label('copy', False))

	def test_third_party_plugin_label_includes_directory_name(self):
		plugin_dir = join(
			dirname(core.command_info._SHIPPED_PLUGINS_DIR),
			'Third-party', 'FMAN-Favorites'
		)
		with patch(
			'core.command_info.get_command_plugin_dir', return_value=plugin_dir
		):
			self.assertEqual(
				'Info: Plugin command - FMAN-Favorites', info_label('favorite', False)
			)

	def test_lookup_passes_command_kind(self):
		with patch(
			'core.command_info.get_command_plugin_dir', return_value=None
		) as lookup:
			info_label('favorite', True)

		lookup.assert_called_once_with('favorite', True)


class ShowCommandInfoTest(TestCase):
	def test_plugin_alert_opens_plugin_directory_on_yes(self):
		pane = Mock()
		plugin_dir = r'C:\Plugins\FMAN-Favorites'
		with patch(
			'core.command_info.get_plugin_dir', return_value=plugin_dir
		), patch('core.command_info.load_json', return_value=[
			{'keys': ['Ctrl+Shift+F'], 'command': 'favorite'}
		]), patch(
			'core.keyword_editor.get_editable_keywords', return_value=['fav']
		), patch('core.command_info.show_alert', return_value=YES) as show_alert:
			result = show_command_info(
				pane, 'favorite', False, 'Favorite', 'bindings.json'
			)

		self.assertTrue(result)
		pane.set_path.assert_called_once_with(as_url(plugin_dir))
		args, kwargs = show_alert.call_args
		self.assertIn('Favorite', args[0])
		self.assertIn('favorite', args[0])
		self.assertIn('FMAN-Favorites', args[0])
		# Mac shows key symbols (⌃⇧F) instead of the binding text:
		self.assertIn(format_shortcut_hint(['Ctrl+Shift+F']), args[0])
		self.assertIn('fav', args[0])
		self.assertEqual(OK | YES, args[1])
		self.assertEqual(OK, args[2])
		self.assertEqual({YES: 'Open plugin directory'}, kwargs['button_texts'])

	def test_builtin_alert_has_only_ok_and_returns_false(self):
		pane = Mock()
		with patch('core.command_info.get_plugin_dir', return_value=None), patch(
			'core.command_info.load_json', return_value=[]
		), patch(
			'core.keyword_editor.get_editable_keywords', return_value=[]
		), patch('core.command_info.show_alert', return_value=OK) as show_alert:
			result = show_command_info(pane, 'copy', False, 'Copy', 'bindings.json')

		self.assertFalse(result)
		pane.set_path.assert_not_called()
		show_alert.assert_called_once_with(show_alert.call_args.args[0])
