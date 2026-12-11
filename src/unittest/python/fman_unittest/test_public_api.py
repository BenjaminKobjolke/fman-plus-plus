from unittest import TestCase
from unittest.mock import Mock, patch

import fman
from fman import fs as fs_api


class PublicApiTest(TestCase):
	def test_get_command_plugin_dir_forwards_to_plugin_support(self):
		plugin_support = Mock()
		plugin_support.get_command_plugin_dir.return_value = 'C:/Plugins/Test'

		with patch('fman._get_plugin_support', return_value=plugin_support):
			result = fman.get_command_plugin_dir('copy', True)

		self.assertEqual('C:/Plugins/Test', result)
		plugin_support.get_command_plugin_dir.assert_called_once_with(
			'copy', True
		)

	def test_show_alert_forwards_button_texts(self):
		ui = Mock()
		button_texts = {fman.YES: 'Delete'}

		with patch('fman._get_ui', return_value=ui):
			fman.show_alert(
				'msg', fman.YES | fman.NO, fman.YES, button_texts=button_texts
			)

		ui.show_alert.assert_called_once_with(
			'msg', fman.YES | fman.NO, fman.YES, button_texts=button_texts
		)

	def test_show_alert_defaults_button_texts_to_none(self):
		ui = Mock()

		with patch('fman._get_ui', return_value=ui):
			fman.show_alert('msg')

		ui.show_alert.assert_called_once_with(
			'msg', fman.OK, fman.OK, button_texts=None
		)

	def test_prepare_copy_batch_forwards_to_mother_fs(self):
		mother_fs = Mock()
		transfers = [('src://a', 'dst://a'), ('src://b', 'dst://b')]
		tasks = [object()]
		mother_fs.prepare_copy_batch.return_value = tasks

		with patch.object(fs_api, '_get_mother_fs', return_value=mother_fs):
			self.assertIs(tasks, fs_api.prepare_copy_batch(transfers))

		mother_fs.prepare_copy_batch.assert_called_once_with(transfers)

	def test_prepare_move_batch_forwards_to_mother_fs(self):
		mother_fs = Mock()
		transfers = [('src://a', 'dst://a'), ('src://b', 'dst://b')]
		tasks = [object()]
		mother_fs.prepare_move_batch.return_value = tasks

		with patch.object(fs_api, '_get_mother_fs', return_value=mother_fs):
			self.assertIs(tasks, fs_api.prepare_move_batch(transfers))

		mother_fs.prepare_move_batch.assert_called_once_with(transfers)
