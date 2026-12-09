from core.miller_columns import previews_enabled, set_previews_enabled, \
	tab_switches_pane
from unittest import TestCase
from unittest.mock import Mock, patch


class MillerColumnsTabSettingTest(TestCase):
	def test_tab_switches_pane_by_default(self):
		with patch('core.miller_columns.get_setting', return_value=True) as get:
			self.assertTrue(tab_switches_pane())
		get.assert_called_once_with(
			'Core Settings.json', 'miller_columns_tab_switches_pane', True
		)

	def test_only_false_keeps_tab_inside_the_columns(self):
		with patch('core.miller_columns.get_setting', return_value=False):
			self.assertFalse(tab_switches_pane())
		with patch('core.miller_columns.get_setting', return_value='no'):
			self.assertTrue(tab_switches_pane())


class MillerColumnsPreviewSettingsTest(TestCase):
	def test_preview_setting_defaults_to_disabled(self):
		with patch('core.miller_columns.get_setting', return_value=False) as get:
			self.assertFalse(previews_enabled())
		get.assert_called_once_with(
			'Core Settings.json', 'miller_columns_previews', False
		)

	def test_setting_updates_all_panes(self):
		window = Mock()
		first, second = Mock(), Mock()
		window.get_panes.return_value = [first, second]
		settings = Mock()
		with patch(
			'core.miller_columns.get_thumbnail_settings', return_value=settings
		), \
				patch('core.miller_columns.save_setting') as save:
			set_previews_enabled(window, True)

		save.assert_called_once_with(
			'Core Settings.json', 'miller_columns_previews', True
		)
		first._widget.set_miller_preview.assert_called_once_with(True, settings)
		second._widget.set_miller_preview.assert_called_once_with(True, settings)

	def test_disabling_previews_clears_the_active_views(self):
		window = Mock()
		pane = Mock()
		window.get_panes.return_value = [pane]
		with patch('core.miller_columns.get_thumbnail_settings') as settings, \
				patch('core.miller_columns.save_setting'):
			set_previews_enabled(window, False)

		settings.assert_not_called()
		pane._widget.set_miller_preview.assert_called_once_with(False, None)
