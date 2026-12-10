from unittest import TestCase
from unittest.mock import MagicMock, patch

from core.commands import (
	ToggleDisguisedProgramColor, ToggleDisguisedProgramWarning
)

_MODULE = 'core.commands.disguised_programs.'


class ToggleDisguisedProgramColorTest(TestCase):
	def test_toggles_setting_recolors_panes_and_reports_state(self):
		self.assertEqual(
			('Toggle disguised program color',),
			ToggleDisguisedProgramColor.aliases
		)
		window = MagicMock()
		window.get_panes.return_value = ['left', 'right']
		with (
			patch(_MODULE + 'is_flag_enabled', side_effect=(True, False)),
			patch(_MODULE + 'save_setting') as save_setting,
			patch(_MODULE + 'apply') as apply,
			patch(_MODULE + 'show_status_message') as show_status,
		):
			command = ToggleDisguisedProgramColor(window)
			command()
			command()
		save_setting.assert_has_calls([
			(('Core Settings.json', 'flag_disguised_programs', False),),
			(('Core Settings.json', 'flag_disguised_programs', True),),
		])
		self.assertEqual(4, apply.call_count)
		show_status.assert_has_calls([
			(('Disguised program color: off',), {'timeout_secs': 3}),
			(('Disguised program color: on',), {'timeout_secs': 3}),
		])


class ToggleDisguisedProgramWarningTest(TestCase):
	def test_toggles_setting_and_reports_state(self):
		self.assertEqual(
			('Toggle disguised program warning',),
			ToggleDisguisedProgramWarning.aliases
		)
		with (
			patch(_MODULE + 'is_confirm_enabled', side_effect=(True, False)),
			patch(_MODULE + 'save_setting') as save_setting,
			patch(_MODULE + 'show_status_message') as show_status,
		):
			command = ToggleDisguisedProgramWarning(None)
			command()
			command()
		save_setting.assert_has_calls([
			(('Core Settings.json', 'confirm_disguised_programs', False),),
			(('Core Settings.json', 'confirm_disguised_programs', True),),
		])
		show_status.assert_has_calls([
			(('Disguised program warning: off',), {'timeout_secs': 3}),
			(('Disguised program warning: on',), {'timeout_secs': 3}),
		])
