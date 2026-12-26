from unittest import TestCase
from unittest.mock import patch

from core import sync_result


class SyncResultTest(TestCase):
	def test_dialog_requires_literal_true(self) -> None:
		cases = ((True, True), (False, False), (1, False), ('true', False))
		for value, expected in cases:
			with (
				self.subTest(value=value),
				patch.object(sync_result, 'get_setting', return_value=value) as get,
			):
				self.assertIs(sync_result.is_enabled(), expected)
				get.assert_called_once_with(
					'Core Settings.json', 'sync_result_dialog', False
				)

	def test_shows_timed_status_message_by_default(self) -> None:
		with (
			patch.object(sync_result, 'is_enabled', return_value=False),
			patch.object(sync_result, 'show_status_message') as status,
			patch.object(sync_result, 'show_alert') as alert,
		):
			sync_result.show_sync_result('x')
		status.assert_called_once_with('x', timeout_secs=5)
		alert.assert_not_called()

	def test_clears_status_before_showing_dialog(self) -> None:
		with (
			patch.object(sync_result, 'is_enabled', return_value=True),
			patch.object(sync_result, 'clear_status_message') as clear,
			patch.object(sync_result, 'show_alert') as alert,
			patch.object(sync_result, 'show_status_message') as status,
		):
			alert.side_effect = lambda _: clear.assert_called_once_with()
			sync_result.show_sync_result('x')
		clear.assert_called_once_with()
		alert.assert_called_once_with('x')
		status.assert_not_called()
